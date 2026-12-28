"""Measure speech recognition on public recordings: python -m evals.asr

Uses the first clips of the Malayalam test set of FLEURS (Google, CC BY 4.0), which are people
reading sentences aloud. The clips are downloaded once, into evals/.data.
"""

import argparse
import asyncio
import csv
import os
import tarfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx2
from gateway.speech import GOOGLE_ASR_MODEL, GoogleSpeech, SpeechError, SpeechProvider

from evals.report import ASR_REPORT, ROOT, AsrReport, Clip
from evals.scoring import error_rates, percentile

DATASET = "google/fleurs, ml_in, test"
BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/ml_in"
DATA = ROOT / ".data" / "fleurs"
CLIPS = 30
INTERVAL = 3.0
ATTEMPTS = 3


class Stream:
    """A file-like view of a download, so that only the start of the archive is fetched."""

    def __init__(self, chunks: Iterator[bytes]) -> None:
        self._chunks = chunks
        self._buffer = b""

    def read(self, size: int) -> bytes:
        while len(self._buffer) < size and (chunk := next(self._chunks, None)):
            self._buffer += chunk
        data, self._buffer = self._buffer[:size], self._buffer[size:]
        return data


def download(count: int, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with httpx2.Client(follow_redirects=True, timeout=30) as client:
        (folder / "test.tsv").write_bytes(client.get(f"{BASE}/test.tsv").raise_for_status().content)
        with client.stream("GET", f"{BASE}/audio/test.tar.gz") as response:
            response.raise_for_status()
            source = Stream(response.iter_bytes())
            with tarfile.open(fileobj=source, mode="r|gz") as archive:  # type: ignore[call-overload]
                for member in archive:
                    if member.isfile() and member.name.endswith(".wav"):
                        data = archive.extractfile(member).read()
                        (folder / Path(member.name).name).write_bytes(data)
                        count -= 1
                    if count == 0:
                        break


def references(folder: Path) -> dict[str, str]:
    """What was read aloud in each file."""
    with (folder / "test.tsv").open(encoding="utf-8", newline="") as file:
        rows = csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE)
        return {row[1]: row[2] for row in rows}


async def measure(
    speech: SpeechProvider, files: list[Path], texts: dict[str, str], interval: float
) -> AsrReport:
    async def transcribe(position: int, file: Path) -> Clip:
        await asyncio.sleep(position * interval)
        for attempt in range(1, ATTEMPTS + 1):
            started = time.perf_counter()
            try:
                transcript = await speech.transcribe(file.read_bytes(), "audio/wav")
            except SpeechError:
                if attempt == ATTEMPTS:
                    raise
                await asyncio.sleep(10 * interval)
            else:
                seconds = round(time.perf_counter() - started, 2)
                return Clip(
                    id=file.stem,
                    reference=texts[file.name],
                    transcript=transcript,
                    seconds=seconds,
                )
        raise AssertionError("unreachable")

    clips = await asyncio.gather(*(transcribe(i, file) for i, file in enumerate(files)))
    word_rate, letter_rate = error_rates([(clip.reference, clip.transcript) for clip in clips])
    times = [clip.seconds for clip in clips]
    return AsrReport(
        measured_at=datetime.now(UTC).isoformat(timespec="seconds"),
        model=GOOGLE_ASR_MODEL,
        dataset=DATASET,
        word_error_rate=round(word_rate, 4),
        character_error_rate=round(letter_rate, 4),
        p50_seconds=percentile(times, 50),
        p95_seconds=percentile(times, 95),
        clips=clips,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips", type=int, default=CLIPS)
    count = parser.parse_args().clips
    if len(list(DATA.glob("*.wav"))) < count:
        download(count, DATA)
    files = sorted(DATA.glob("*.wav"))[:count]
    speech = GoogleSpeech(os.environ["GEMINI_API_KEY"], "http://localhost:8006")
    report = asyncio.run(measure(speech, files, references(DATA), INTERVAL))
    ASR_REPORT.write_text(report.model_dump_json(indent=1) + "\n", "utf-8", newline="\n")
    print(report.model_dump_json(indent=1, exclude={"clips"}))


if __name__ == "__main__":
    main()

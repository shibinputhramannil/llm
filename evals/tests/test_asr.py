import io
from pathlib import Path

from gateway.speech import Audio, SpeechError

from evals.asr import Stream, measure, references


class Speech:
    def __init__(self) -> None:
        self.failed = False

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        if not self.failed:
            self.failed = True
            raise SpeechError(429, "busy")
        return "ഒന്ന് മൂന്ന്"

    async def synthesize(self, text: str) -> Audio:
        raise NotImplementedError

    async def close(self) -> None: ...


async def test_measure_retries_and_scores(tmp_path: Path) -> None:
    (tmp_path / "7.wav").write_bytes(b"RIFF")
    (tmp_path / "test.tsv").write_text("1\t7.wav\tഒന്ന്, രണ്ട്.\tx\n", encoding="utf-8")
    texts = references(tmp_path)
    report = await measure(Speech(), [tmp_path / "7.wav"], texts, interval=0)
    assert report.word_error_rate == 0.5
    assert report.clips[0].reference == "ഒന്ന്, രണ്ട്."


def test_stream_reads_across_chunks() -> None:
    source = io.BytesIO(b"abcdefg")
    stream = Stream(iter(lambda: source.read(2), b""))
    assert [stream.read(3), stream.read(3), stream.read(3)] == [b"abc", b"def", b"g"]

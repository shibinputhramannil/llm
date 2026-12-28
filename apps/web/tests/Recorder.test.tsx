import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Recorder } from "@/components/Recorder";
import { ask, GatewayError, speak, transcribe } from "@/lib/gateway";

vi.mock("@/lib/gateway", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/gateway")>()),
  transcribe: vi.fn(),
  ask: vi.fn(),
  speak: vi.fn(),
}));

const stopTrack = vi.fn();
const getUserMedia = vi.fn();

class FakeMediaRecorder {
  mimeType = "audio/webm;codecs=opus";
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  state = "inactive";
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["voice"]) });
    this.onstop?.();
  }
}

beforeEach(() => {
  vi.resetAllMocks();
  getUserMedia.mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] });
  vi.stubGlobal("MediaRecorder", FakeMediaRecorder);
  Object.defineProperty(navigator, "mediaDevices", {
    value: { getUserMedia },
    configurable: true,
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function recordOnce() {
  fireEvent.click(screen.getByRole("button", { name: /Record/ }));
  fireEvent.click(await screen.findByRole("button", { name: /Stop/ }));
}

test("records, sends the audio, shows the labelled stub and frees the mic", async () => {
  vi.mocked(transcribe).mockResolvedValue({ text: "ശരി", language: "ml", is_stub: true });
  render(<Recorder />);
  await recordOnce();

  expect(await screen.findByText("ശരി")).toBeTruthy();
  expect(screen.getByText(/Placeholder text/)).toBeTruthy();
  const audio = vi.mocked(transcribe).mock.calls[0][0];
  expect(audio.type).toBe("audio/webm;codecs=opus");
  expect(audio.size).toBe(5);
  expect(screen.getByLabelText("Your recording").getAttribute("src")).toMatch(/^blob:/);
  expect(ask).not.toHaveBeenCalled();
  expect(stopTrack).toHaveBeenCalledOnce();
  expect(screen.getByRole("button", { name: /Record/ })).toBeTruthy();
});

test("explains a denied microphone and lets the user retry", async () => {
  getUserMedia.mockRejectedValue(new Error("denied"));
  render(<Recorder />);
  fireEvent.click(screen.getByRole("button"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/microphone/);
  expect(screen.getByRole("button", { name: /Record/ })).toHaveProperty("disabled", false);
});

test("explains a failed request", async () => {
  vi.mocked(transcribe).mockRejectedValue(new Error("offline"));
  render(<Recorder />);
  await recordOnce();
  expect((await screen.findByRole("alert")).textContent).toMatch(/connection/);
  expect(screen.getByLabelText("Your recording")).toBeTruthy();
});

test("explains an unsupported browser", async () => {
  vi.stubGlobal("MediaRecorder", undefined);
  render(<Recorder />);
  fireEvent.click(screen.getByRole("button"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/HTTPS/);
});

test("frees the mic when the page is left mid-recording", async () => {
  const { unmount } = render(<Recorder />);
  fireEvent.click(screen.getByRole("button"));
  await screen.findByRole("button", { name: /Stop/ });
  unmount();
  expect(stopTrack).toHaveBeenCalled();
});

test("shows how long it has been recording", async () => {
  render(<Recorder />);
  fireEvent.click(screen.getByRole("button"));
  expect(await screen.findByText(/Recording 0s/)).toBeTruthy();
  expect(await screen.findByText(/Recording 1s/, {}, { timeout: 3000 })).toBeTruthy();
});

const HEARD = { text: "നാളെ മഴ പെയ്യുമോ?", language: "ml", is_stub: false };
const SOURCES = [
  { name: "Open-Meteo.com", url: "https://open-meteo.com/", date: null },
  { name: "example.com", url: "https://example.com/news", date: "2026-12-24" },
];

test("shows the question, then speaks the answer and links its dated sources", async () => {
  vi.mocked(transcribe).mockResolvedValue(HEARD);
  vi.mocked(ask).mockResolvedValue({ reply: "മഴ പെയ്യാം.", sources: SOURCES });
  vi.mocked(speak).mockResolvedValue(new Blob(["mp3"]));
  render(<Recorder />);
  await recordOnce();
  expect((await screen.findByLabelText("Spoken answer")).getAttribute("src")).toMatch(/^blob:/);
  expect(screen.getByText(HEARD.text)).toBeTruthy();
  expect(screen.getByText("മഴ പെയ്യാം.")).toBeTruthy();
  const links = screen.getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual(SOURCES.map(({ url }) => url));
  expect(links[0].parentElement?.textContent).toBe("Open-Meteo.com");
  expect(links[1].parentElement?.textContent).toMatch(/^example\.com · .*ഡിസംബർ.*24|24.*ഡിസംബർ/);
  expect(speak).toHaveBeenCalledWith("മഴ പെയ്യാം.");
});

test("keeps the conversation for follow-ups and shows no source for a question", async () => {
  vi.mocked(transcribe).mockResolvedValue(HEARD);
  vi.mocked(ask).mockResolvedValue({ reply: "ഏത് സ്ഥലം?", sources: [] });
  vi.mocked(speak).mockResolvedValue(new Blob(["mp3"]));
  render(<Recorder />);
  await recordOnce();
  expect(await screen.findByText("ഏത് സ്ഥലം?")).toBeTruthy();
  expect(screen.queryByText(/Sources/)).toBeNull();
  await screen.findByRole("button", { name: /Record/ });
  await recordOnce();
  await screen.findByLabelText("Spoken answer");
  const [first, second] = vi.mocked(ask).mock.calls;
  expect(first[1]).toMatch(/^[0-9a-f-]{36}$/);
  expect(second[1]).toBe(first[1]);
});

test("keeps the question on screen when the assistant fails", async () => {
  vi.mocked(transcribe).mockResolvedValue(HEARD);
  vi.mocked(ask).mockRejectedValue(new GatewayError("Out of credits."));
  render(<Recorder />);
  await recordOnce();
  expect((await screen.findByRole("alert")).textContent).toBe("Out of credits.");
  expect(screen.getByText(HEARD.text)).toBeTruthy();
  expect(speak).not.toHaveBeenCalled();
});

test("keeps the written answer when speech fails", async () => {
  vi.mocked(transcribe).mockResolvedValue(HEARD);
  vi.mocked(ask).mockResolvedValue({ reply: "മഴ പെയ്യാം.", sources: SOURCES });
  vi.mocked(speak).mockRejectedValue(new GatewayError("Busy."));
  render(<Recorder />);
  await recordOnce();
  expect((await screen.findByRole("alert")).textContent).toBe("Busy.");
  expect(screen.getByText("മഴ പെയ്യാം.")).toBeTruthy();
});

test("says so when no speech was heard", async () => {
  vi.mocked(transcribe).mockResolvedValue({ text: "", language: "ml", is_stub: false });
  render(<Recorder />);
  await recordOnce();
  expect((await screen.findByRole("alert")).textContent).toMatch(/No speech was heard/);
  expect(speak).not.toHaveBeenCalled();
});

test("stops by itself before the speech service limit", async () => {
  vi.mocked(transcribe).mockResolvedValue({ text: "ശരി", language: "ml", is_stub: true });
  render(<Recorder />);
  fireEvent.click(screen.getByRole("button"));
  await screen.findByRole("button", { name: /Stop/ });
  const now = Date.now();
  const clock = vi.spyOn(Date, "now").mockReturnValue(now + 28_500);
  expect(await screen.findByText("ശരി")).toBeTruthy();
  clock.mockRestore();
  expect(transcribe).toHaveBeenCalledOnce();
});

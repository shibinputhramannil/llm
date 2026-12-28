import { afterEach, expect, test, vi } from "vitest";
import { ask, GatewayError, speak, transcribe } from "@/lib/gateway";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(response: Response) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

test("posts the recording as the audio form field", async () => {
  const reply = { text: "ശരി", language: "ml", is_stub: false };
  const fetchMock = stubFetch(Response.json(reply));
  await expect(transcribe(new Blob(["abc"], { type: "audio/webm" }))).resolves.toEqual(reply);

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://localhost:8000/transcribe");
  expect(init.method).toBe("POST");
  const sent = init.body.get("audio") as File;
  expect(sent.type).toBe("audio/webm");
  expect(sent.size).toBe(3);
});

test("requests speech for the text", async () => {
  const fetchMock = stubFetch(new Response("mp3"));
  expect((await speak("ശരി")).size).toBe(3);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://localhost:8000/speak");
  expect(JSON.parse(init.body)).toEqual({ text: "ശരി" });
});

test("asks a question within a conversation", async () => {
  const source = { name: "Open-Meteo.com", url: "https://open-meteo.com/", date: null };
  const reply = { reply: "മഴ പെയ്യാം.", sources: [source] };
  const fetchMock = stubFetch(Response.json(reply));
  await expect(ask("നാളെ?", "conversation-1")).resolves.toEqual(reply);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://localhost:8000/ask");
  expect(JSON.parse(init.body)).toEqual({ text: "നാളെ?", conversation_id: "conversation-1" });
});

test("surfaces the gateway's error message", async () => {
  stubFetch(Response.json({ detail: "Out of credits." }, { status: 503 }));
  await expect(speak("ശരി")).rejects.toThrow(new GatewayError("Out of credits."));
});

test("falls back to the status when the error has no message", async () => {
  stubFetch(new Response("<html>", { status: 502 }));
  await expect(speak("ശരി")).rejects.toThrow("502");
});

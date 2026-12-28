export interface Transcription {
  text: string;
  language: string;
  is_stub: boolean;
}

const GATEWAY_URL = process.env.NEXT_PUBLIC_GATEWAY_URL || "http://localhost:8000";

/** The gateway replied with an error. The message is safe to show to the user. */
export class GatewayError extends Error {}

async function post(path: string, init: RequestInit): Promise<Response> {
  const response = await fetch(`${GATEWAY_URL}${path}`, { method: "POST", ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : null;
    throw new GatewayError(detail ?? `The server returned an error (${response.status}).`);
  }
  return response;
}

/** Turns one recording into text. */
export async function transcribe(audio: Blob): Promise<Transcription> {
  const body = new FormData();
  body.append("audio", audio, "recording");
  return (await (await post("/transcribe", { body })).json()) as Transcription;
}

export interface Source {
  name: string;
  url: string;
  /** When it was published or measured, such as "2026-12-24", if known. */
  date: string | null;
}

export interface Answer {
  reply: string;
  /** What the reply is based on. Empty for small talk, sums and questions back to the user. */
  sources: Source[];
}

function postJson(path: string, body: unknown): Promise<Response> {
  return post(path, {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Asks the assistant a question. Reuse the conversation ID for follow-up questions. */
export async function ask(text: string, conversationId: string): Promise<Answer> {
  const response = await postJson("/ask", { text, conversation_id: conversationId });
  return (await response.json()) as Answer;
}

/** Turns Malayalam text into spoken audio. */
export async function speak(text: string): Promise<Blob> {
  return (await postJson("/speak", { text })).blob();
}

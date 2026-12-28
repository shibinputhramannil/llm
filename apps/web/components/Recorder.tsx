"use client";

import { useEffect, useRef, useState } from "react";
import {
  ask,
  GatewayError,
  speak,
  transcribe,
  type Answer,
  type Transcription,
} from "@/lib/gateway";

// The speech service accepts at most 30 seconds.
const MAX_SECONDS = 28;

type Status = "idle" | "starting" | "recording" | "sending" | "thinking";

const LABELS: Record<Status, string> = {
  idle: "സംസാരിക്കുക · Record",
  starting: "കാത്തിരിക്കുക · Starting…",
  recording: "നിർത്തുക · Stop",
  sending: "അയയ്ക്കുന്നു · Sending…",
  thinking: "തിരയുന്നു · Looking it up…",
};

const ERRORS = {
  unsupported: "This browser cannot record here. Use HTTPS or localhost.",
  microphone: "Could not use the microphone. Check its permission and try again.",
  silence: "No speech was heard. Check that the right microphone is selected and try again.",
  request: "Could not send the recording. Check your connection and try again.",
};

function formatDate(date: string): string {
  return new Date(date).toLocaleDateString("ml-IN", { dateStyle: "long", timeZone: "UTC" });
}

export function Recorder() {
  const [status, setStatus] = useState<Status>("idle");
  const [result, setResult] = useState<Transcription | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [playbackUrl, setPlaybackUrl] = useState<string | null>(null);
  const [speechUrl, setSpeechUrl] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  // One conversation per page load, so follow-up questions keep their context.
  const conversationRef = useRef<string | null>(null);
  const mountedRef = useRef(false);

  function releaseMicrophone() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      releaseMicrophone();
    };
  }, []);

  useEffect(() => {
    if (status !== "recording") return;
    const startedAt = Date.now();
    const timer = setInterval(() => {
      const elapsed = Math.floor((Date.now() - startedAt) / 1000);
      setSeconds(elapsed);
      if (elapsed >= MAX_SECONDS) stop();
    }, 250);
    return () => clearInterval(timer);
  }, [status]);

  useEffect(() => {
    if (!playbackUrl) return;
    return () => URL.revokeObjectURL(playbackUrl);
  }, [playbackUrl]);

  useEffect(() => {
    if (!speechUrl) return;
    return () => URL.revokeObjectURL(speechUrl);
  }, [speechUrl]);

  async function send(audio: Blob) {
    setStatus("sending");
    setPlaybackUrl(URL.createObjectURL(audio));
    try {
      const transcription = await transcribe(audio);
      if (!transcription.text) {
        setError(ERRORS.silence);
        return;
      }
      // Show each step as soon as it arrives.
      setResult(transcription);
      if (transcription.is_stub) return;
      setStatus("thinking");
      conversationRef.current ??= crypto.randomUUID();
      const reply = await ask(transcription.text, conversationRef.current);
      setAnswer(reply);
      const speech = await speak(reply.reply);
      if (mountedRef.current) setSpeechUrl(URL.createObjectURL(speech));
    } catch (cause) {
      setError(cause instanceof GatewayError ? cause.message : ERRORS.request);
    } finally {
      setStatus("idle");
    }
  }

  async function start() {
    setError(null);
    setResult(null);
    setAnswer(null);
    setPlaybackUrl(null);
    setSpeechUrl(null);
    setSeconds(0);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError(ERRORS.unsupported);
      return;
    }
    setStatus("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      if (!mountedRef.current) {
        // The user left the page while the permission prompt was open.
        releaseMicrophone();
        return;
      }
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.ondataavailable = (event) => chunks.push(event.data);
      recorder.onstop = () => {
        releaseMicrophone();
        if (mountedRef.current) {
          void send(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }));
        }
      };
      recorder.start();
      recorderRef.current = recorder;
      setStatus("recording");
    } catch {
      releaseMicrophone();
      setError(ERRORS.microphone);
      setStatus("idle");
    }
  }

  function stop() {
    // Block a second click until onstop fires.
    setStatus("sending");
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  }

  return (
    <section>
      <button
        type="button"
        className="record"
        data-recording={status === "recording"}
        disabled={status !== "idle" && status !== "recording"}
        onClick={status === "recording" ? stop : start}
      >
        {LABELS[status]}
      </button>
      {status === "recording" && (
        <p className="error">
          <span aria-hidden="true">● </span>റെക്കോർഡ് ചെയ്യുന്നു · Recording {seconds}s / {MAX_SECONDS}s
        </p>
      )}
      {playbackUrl && (
        <div>
          <p>നിങ്ങളുടെ ശബ്ദം · Your recording</p>
          <audio controls src={playbackUrl} aria-label="Your recording" />
        </div>
      )}
      <div aria-live="polite">
        {result && (
          <>
            <p>നിങ്ങൾ പറഞ്ഞത് · You said</p>
            <p lang={result.language}>{result.text}</p>
            {result.is_stub && (
              <p lang="en" className="hint">
                Placeholder text: no speech service key is set.
              </p>
            )}
          </>
        )}
        {answer && (
          <>
            <p>മറുപടി · Answer</p>
            <p lang="ml" className="answer">
              {answer.reply}
            </p>
            {answer.sources.length > 0 && (
              <>
                <p className="hint">ഉറവിടം · Sources</p>
                <ul className="sources">
                  {answer.sources.map(({ name, url, date }) => (
                    <li key={url}>
                      <a href={url} target="_blank" rel="noreferrer">
                        {name}
                      </a>
                      {date && ` · ${formatDate(date)}`}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </div>
      {speechUrl && <audio controls autoPlay src={speechUrl} aria-label="Spoken answer" />}
      {error && (
        <p role="alert" lang="en" className="error">
          {error}
        </p>
      )}
    </section>
  );
}

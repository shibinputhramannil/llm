# Architecture: current state

[PROJECT.md](../PROJECT.md) describes the target design. This page describes what
exists today (Milestone 5).

```text
Browser (Next.js page, MediaRecorder)
   ↓ POST /transcribe, audio            ↑ text
Gateway (FastAPI) → Google speech-to-text (gemini-transcribe-1)
   ↓ POST /ask, text                    ↑ answer and its sources
Gateway → Agent (LangGraph, Gemini Flash-Lite or Gemma) → MCP servers
              weather   → Open-Meteo
              prices    → Kerala Chicken, ECOSTAT, gold merchants' association
              seasafety → Kerala State Disaster Management Authority
              search    → Tavily web search
   ↓ POST /speak, answer                ↑ WAV
Gateway (FastAPI) → TTS service (Piper, on this machine)
```

The page shows each step as soon as it arrives.

The browser calls the gateway directly, so the gateway must list the web origin in
`GATEWAY_CORS_ORIGINS`.

## Speech and models

Everything runs on free plans, because the project has no budget. We used Sarvam AI until its
credits ran out on 2026-12-25; it still works as a paid option.

- *Speech-to-text:* Google's `gemini-transcribe-1`. PROJECT.md plans for Whisper, but published
  results show it performing poorly on Malayalam without fine-tuning, and the development machine
  has no NVIDIA GPU. Google sometimes writes a Malayalam word in Tamil letters, so the gateway
  converts them.
- *Text-to-speech:* Piper in [services/tts](../services/tts), on the processor. It makes about 5
  seconds of speech in half a second. Google's own voice was reported to allow only about 10 free
  requests a day.

On 30 clips of the public FLEURS test set, the word error rate was 15.2% and the character error rate
2.6%. Most differences were spelling and word breaks. It has not been measured on real users.

Providers sit behind the `SpeechProvider` protocol in
[speech.py](../services/gateway/gateway/speech.py), so the fine-tuned model from Milestone 6 can
replace them by implementing the same methods.

## Agent

The graph has two nodes. `respond` asks the model for a lookup or a reply; `look_up` runs the
tools and returns to `respond`.

Conversations are kept in memory by conversation ID, one per page load. They are lost when
the agent restarts, and old ones are not removed until then. Only questions and replies are
kept, not tool results, so a follow-up question is looked up again.

**Keeping answers true.** Rules in the prompt were not enough: the model named a former chief
minister as the current one. The code now enforces these:

- *Look it up first.* The model's first move must be a tool call. The only way to skip a lookup
  is `ReplyWithoutFacts`, meant for greetings, questions back to the user and similar.
- *Check the figures.* Each number in a reply must appear in the results, the question or the
  prompt ([figures.py](../services/agent/agent/figures.py)). Otherwise the model gets one chance
  to correct it. If it fails, the user hears that the answer could not be confirmed. Whole
  numbers up to 10 are not checked, because they are often counts.
- *Show the source.* The model ends its reply with the ids of the results it used. The page
  shows them as links with their dates.
- *Leave doses to experts.* A reply with a medicine dose or the strength of a farm chemical is sent
  back in the same way ([doses.py](../services/agent/agent/doses.py)).
- *Do sums in code.* `calculate` does the arithmetic.

These do not catch everything. A wrong name, or a correct number attached to the wrong thing,
can still get through, and the sources themselves can be wrong.

**Model.** The agent tries the models in `AGENT_LLM_MODELS` in order, because free models are often
overloaded and each has its own daily limit. `AGENT_LLM_BASE_URL` can point to another
OpenAI-compatible server, which must support `tool_choice="required"`. After the first lookup the
agent uses `"auto"`: when a tool call was required every time, `gemma4` repeated lookups instead
of replying. Gemini 3 also wants a signature on earlier tool calls, which
[model.py](../services/agent/agent/model.py) adds.

## MCP servers

Each result carries its `sources`, with a name, link and date.

### Weather

`get_forecast(place, day, state)`, for today to seven days ahead.

- Kerala's districts and their older names use fixed coordinates, because the geocoder puts
  "Calicut" in the Andaman Islands and does not know "Wayanad".
- `rain_summary` states the rain forecast in words. Given only raw numbers, the model read
  "93% chance, 0.0 mm" as no rain.
- Requests are retried, because the service sometimes drops connections.

### Prices

Pages are cached for 10 minutes.

- `get_chicken_price()`: rate per kg of live bird at Kudumbashree outlets. The site gives no date,
  and had no rate for Pathanamthitta or Idukki when we checked.
- `get_gold_price()`: gold per gram and per pavan, and silver, read from the association's page.
- `get_commodity_price(item)`: state averages from two daily lists, retail and wholesale. Prices
  per quintal, 100 g, dozen or 1,000 pieces are converted to per kg or per piece in code. Each
  list keeps its own date, because they are often from different days, and lists more than 10
  days old are ignored. Items appear only once markets have reported them, so a list can be short
  on a holiday. The lists by district were empty when we checked.

### Sea safety

`get_sea_warnings(day)` reads the authority's fishermen's and high-wave notices. The fishermen's
notice for Kerala usually covers one day only. The code works out whether it covers the day asked
about, because the model took "no restriction today" to mean tomorrow as well. Notices more than
one day old are refused.

### Search

`web_search(query)` returns text from up to eight pages, found by Tavily. With only a Sarvam key it
uses Sarvam instead, through one agent it keeps in that account.
Web pages are untrusted: the prompt
tells the model not to follow instructions in them, and no tool can change anything.

## Evaluation

[evals](../evals/README.md) asks the agent 115 questions in a frozen copy of the outside world, and CI
blocks a change if the measured quality is too low or out of date.

## Gateway

**Limits.** Each user (by IP address) gets 30 requests a minute, and everyone together gets 300
recordings a day. Redis holds the counts, so several gateways can share them; they expire by
themselves. If Redis is down, each gateway counts in its own memory. Behind a reverse proxy, set
`FORWARDED_ALLOW_IPS` to the proxy's address, or every user will share one limit. With Docker
Desktop, all local requests already come from one address.

**Watching it.** Each request writes one JSON line with its id, route, status and time, and never
the IP address, question or answer. The reply carries the same id in `X-Request-ID`. `GET /metrics`
gives Prometheus the response times by route and status. It has no login, so a public deployment
must block that path at the proxy.

## Gateway API

### `GET /health`

Returns `200 {"status": "ok"}`.

### `POST /transcribe`

Takes a multipart form with one file field, `audio`, of up to 30 seconds.

```json
{ "text": "നമസ്കാരം", "language": "ml", "is_stub": false }
```

`text` is empty when no speech was recognised. `is_stub` is true when no API key is set;
the text is then a fixed placeholder.

### `POST /ask`

Takes `{"text": "...", "conversation_id": "..."}`. Reuse the ID for follow-up questions.

```json
{
  "reply": "ഡിസംബർ 24 ലെ കണക്ക് പ്രകാരം തക്കാളിയുടെ ചില്ലറ വില കിലോയ്ക്ക് 37 രൂപയാണ്.",
  "sources": [
    {
      "name": "Kerala Economics & Statistics Department, retail",
      "url": "https://www.ecostat.kerala.gov.in/price-bulletin",
      "date": "2026-12-24"
    }
  ]
}
```

`sources` has up to three entries. It is empty for small talk, sums and questions back to the
user, and when nothing was found. `date` is null when unknown.

### `POST /speak`

Takes `{"text": "..."}`, up to 2,500 characters, and returns audio: WAV from
Piper, MP3 from Sarvam.

### Errors

Errors have a `detail` message that is safe to show to users, except for 422 validation
errors, where `detail` is a list.

| Status | Cause |
| --- | --- |
| 400 | The audio file is empty |
| 411 | The request does not say how long it is |
| 413 | The file is larger than `GATEWAY_MAX_AUDIO_BYTES` (10 MiB by default) |
| 415 | The file's content type is not `audio/*` |
| 422 | The request is invalid, or the speech provider could not process the audio or text |
| 429 | Too many requests, or a provider's limit was reached. `Retry-After` is set for ours |
| 502, 504 | A provider or the agent failed, could not be reached, or was too slow |
| 503 | The key is missing or rejected, the account has no credits, or tools are unavailable |

## Privacy

- The gateway does not store audio. No service logs audio, questions or answers.
- The agent keeps the text of conversations in memory until it restarts.
- Open-Meteo receives place names and coordinates only. The price and warning sites receive no
  part of the question.
- Google receives the recordings and text. On the free plan it may use them to improve its products
  and have people review them. The page tells users so. Tavily receives the search queries.

## Known limits

- Scheme documents are not indexed yet: the RAG tool planned for Milestone 4 is not built, and
  scheme questions use web search.
- There is no official daily source for fish prices. They come from news reports, which can be
  days old or cover one town only.
- Answers often miss the 3 second target. On 2026-12-25 one call to a free Google model took from 1
  to over 20 seconds, and an answer needs at least two.
- There is no login yet, and each request uses the free daily limits. Docker Compose therefore
  publishes both ports on `127.0.0.1` only.
- Browsers only allow recording on HTTPS or `localhost`, so testing from a phone needs an
  HTTPS address.
- The page is not yet an installable PWA (no manifest or service worker).

# KeralaAgent

An open-source, Malayalam-first voice assistant for low-connectivity users such as
fishermen, farmers and small shopkeepers. See [PROJECT.md](PROJECT.md) for the full plan.

**Status: Milestone 5 of 8.** Ask a question in Malayalam and hear the answer, with links to
where it came from. Every fact is looked up when you ask:

| Question | Source |
| --- | --- |
| Chicken rate | Kerala Chicken (Kudumbashree), for live birds |
| Vegetables, groceries, spices, coconut, rubber | Kerala Economics & Statistics Department |
| Gold and silver | All Kerala Gold & Silver Merchants Association |
| Going to sea | Kerala State Disaster Management Authority |
| Weather | Open-Meteo |
| News, fish and fuel prices, schemes, office holders and everything else | Web search |

Answers can still be wrong, so check anything important at the linked source. Scheme documents
are found by web search for now: the planned document search (RAG) is not built.

## Measured quality

Measured on 2026-12-28 with the free models:

| | Result |
| --- | --- |
| Right answers | 93.9% (108 of 115 questions) |
| Right tools | 97.4% (112 of 115) |
| Agent response time, without speech | p50 5.6 s, p95 16.1 s |
| Speech recognition, word error rate | 15.2% (30 FLEURS clips) |
| Speech recognition, character error rate | 2.6% |

We wrote the questions ourselves, and the web pages in them are made up, so this does not measure the
real web search or real users. Of the seven answers marked wrong, two were right but worded in a way
the scoring did not expect. The others: it gave up on copra and arecanut prices, did not look up the
weather for two places in Tamil Nadu, and repeated the strength of a farm chemical that it should have
left to an expert. The response time misses the 3 second goal. See [evals](evals/README.md) for the
method.

These results are from before the latest fixes to the agent, which have not been fully measured yet.

## Set up the free services

The app runs without paying anyone. No card is needed.

1. Create a [Google Gemini key](https://aistudio.google.com/apikey) for speech-to-text and the
   language model. Do not set up billing.
2. Create a [Tavily key](https://app.tavily.com) for web search: 1,000 searches a month. Without
   it, prices, weather and sea warnings still work, but news and other web questions do not.
3. Copy `.env.example` to `.env` if you have not already, and set `GEMINI_API_KEY` and
   `TAVILY_API_KEY`.

Replies are spoken by [Piper](https://github.com/OHF-Voice/piper1-gpl) on your own machine. Set
`TTS_VOICE` to `meera` or `arjun`.

Without a Google key, the app runs in stub mode: it returns placeholder text and sends nothing.

**Limits.** Google allows 300 recordings a day on the free plan, and each language model has its
own daily limit, shown in [AI Studio](https://aistudio.google.com/rate-limit). When one model is
busy or used up, the app tries the next.

**Privacy.** On the free plan, Google may use what you say to improve its products, and people
may review it. Do not use it for private matters.

**Sarvam AI (paid) instead.** Leave the two free keys empty and set `SARVAM_API_KEY`,
`AGENT_LLM_API_KEY` (the same key), `AGENT_LLM_BASE_URL=https://api.sarvam.ai/v2` and
`AGENT_LLM_MODELS=gemma4`. For web search the app then creates a small agent in the Sarvam
account, named `voice-assistant-web-search-v1`. Credits are added on Sarvam's
[billing page](https://indus.sarvam.ai/billing).

## Run with Docker

Requires Docker with Compose.

```sh
docker compose up --build
```

- Web page: <http://localhost:3000>
- Gateway health: <http://localhost:8000/health>
- API docs: <http://localhost:8000/docs>

The defaults work without a `.env` file. To change ports or limits, copy `.env.example`
to `.env` and edit it. If you change a port, update `NEXT_PUBLIC_GATEWAY_URL` and
`GATEWAY_CORS_ORIGINS` to match, then rebuild.

## Run without Docker

Each Python service (Python 3.14) runs from its own folder, in its own terminal. Install it once:

```sh
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Then start it. These ports match the defaults in the code:

| Folder | Command | `PORT` |
| --- | --- | --- |
| `mcp_servers/weather` | `python -m weather_mcp.server` | 8001 |
| `mcp_servers/prices` | `python -m prices_mcp.server` | 8003 |
| `mcp_servers/search` | `python -m search_mcp.server` | 8004 |
| `mcp_servers/seasafety` | `python -m seasafety_mcp.server` | 8005 |
| `services/tts` | `python -m uvicorn tts.main:app --port 8006` | |
| `services/agent` | `python -m uvicorn agent.main:app --port 8002` | |
| `services/gateway` | `python -m uvicorn gateway.main:app --port 8000` | |

Set `PORT` in the environment of the four `mcp_servers`, `TAVILY_API_KEY` for
the search server, `AGENT_LLM_API_KEY` for the agent and `GEMINI_API_KEY` for the gateway. For
`services/tts`, first download a voice into its `voices` folder: the links are in its
[Dockerfile](services/tts/Dockerfile). Only Docker Compose reads `.env`.

Web (Node 22.12 or later), from `apps/web`:

```sh
npm install
npm run dev
```

## Test

From each folder in `services` and `mcp_servers`:

```sh
python -m pytest
python -m ruff check .
python -m mypy
```

From `apps/web`:

```sh
npm test
npm run typecheck
npm run build
```

From `evals`, see [evals/README.md](evals/README.md) to measure the answers.

GitHub Actions runs all of this on every change, starts the whole stack in stub mode, and checks the
last measured quality ([ci.yml](.github/workflows/ci.yml)).

## Layout

| Path | Contents |
| --- | --- |
| [apps/web](apps/web) | Next.js page with the recorder |
| [services/gateway](services/gateway) | FastAPI gateway: speech, and access to the agent |
| [services/agent](services/agent) | LangGraph agent |
| [services/tts](services/tts) | Malayalam voice (Piper) |
| [mcp_servers/weather](mcp_servers/weather) | Weather forecast as an MCP tool |
| [mcp_servers/prices](mcp_servers/prices) | Chicken, gold and commodity prices as MCP tools |
| [mcp_servers/search](mcp_servers/search) | Web search as an MCP tool |
| [mcp_servers/seasafety](mcp_servers/seasafety) | Official fishermen's and high-wave notices as an MCP tool |
| [evals](evals) | Test questions, scoring and the quality gate |
| [docs/architecture.md](docs/architecture.md) | What exists today, and the API |

## Credits

- Speech recognition is measured on [FLEURS](https://huggingface.co/datasets/google/fleurs)
  (Google, CC BY 4.0).
- Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0). Its free API is for
  non-commercial use only.
- Speech by [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0). Its
  [Malayalam voices](https://huggingface.co/rhasspy/piper-voices) were trained on the Indic TTS
  corpus: check that corpus's licence before publishing or selling anything made with them.
- Prices and notices come from the public pages of the organisations listed above. None of them
  has endorsed this project. Check their terms before using it commercially.

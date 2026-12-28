# KeralaAgent: project overview

## 1. Vision

KeralaAgent is an open-source Malayalam-first voice assistant platform. A user speaks
Malayalam, and an agent calls real-world tools (weather, market prices, government
schemes) and replies in Malayalam speech. It is built for low-connectivity users such
as fishermen, farmers and small shopkeepers.

## 2. Goals

- Malayalam speech in, Malayalam speech out, with end-to-end latency under 3 s.
- A stateful agent that picks tools and asks follow-up questions.
- Tools exposed as MCP servers, so any MCP-compatible client can reuse them.
- An evaluation pipeline that blocks releases when quality drops.
- A public Malayalam benchmark and dataset.

Non-goals for v1: a mobile app, multi-language support beyond Malayalam and English,
and payments.

## 3. Architecture

```text
User (voice, web/PWA)
   ↓ audio
[Next.js client] → [FastAPI gateway: auth, rate limit, semantic cache]
   ↓
[ASR: Whisper, fine-tuned for Malayalam]
   ↓ text
[LangGraph agent: planner → tool router → responder]
   ↓ MCP calls
[MCP servers: weather | market-prices | schemes-RAG | sea-safety]
   ↓ text
[TTS: Malayalam voice model]
   ↓ audio
User
```

LLM serving runs through vLLM, which hosts an open model. A hosted API acts as a
fallback.

## 4. Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | Next.js, a PWA with a mic button |
| Gateway | FastAPI, Redis for the cache and rate limits |
| ASR | Whisper, fine-tuned with LoRA |
| Agent | LangGraph, Pydantic models |
| Tools | MCP servers in Python |
| LLM | An open multilingual model served with vLLM, plus an API fallback |
| RAG | Postgres with pgvector |
| Evals | Ragas and DeepEval, run in CI |
| Observability | Langfuse or OpenTelemetry |
| DevOps | Docker Compose, GitHub Actions |

## 5. Repo structure

```text
keralaagent/
  apps/web/            # Next.js PWA
  services/gateway/    # FastAPI
  services/agent/      # LangGraph graph, prompts
  services/asr/        # Whisper inference + fine-tune scripts
  services/tts/
  mcp_servers/
    weather/ prices/ schemes/ seasafety/
  data/                # dataset builders, benchmark
  evals/               # test sets, scoring, CI gates
  docs/                # architecture, write-ups
  docker-compose.yml
  CLAUDE.md
```

## 6. Milestones

1. **Week 1: skeleton.** Set up the repo, Docker Compose, a FastAPI health route and
   the Next.js mic recorder.
2. **Week 2: voice loop.** Run off-the-shelf Whisper and TTS and get a basic echo-style
   round trip working.
3. **Week 3: agent and one MCP tool.** Build a LangGraph agent with a weather MCP server.
4. **Week 4: more tools and RAG.** Add market prices and a schemes-RAG tool built from
   public Malayalam and English documents.
5. **Week 5: evals.** Write 100+ test cases, add the CI gate, and record WER, tool-call
   accuracy and latency.
6. **Week 6: fine-tuning.** Fine-tune ASR with LoRA on Malayalam data and compare WER
   before and after.
7. **Week 7: serving and performance.** Move the LLM to vLLM, benchmark p50/p95 latency,
   and add the semantic cache.
8. **Week 8: ship.** Deploy, record a demo video, write the README and a blog post, and
   publish the benchmark.

## 7. Success metrics

- Malayalam word error rate before and after fine-tuning.
- Tool-call accuracy on the eval set.
- p50 and p95 end-to-end latency.
- Cost per request.
- Number of real pilot users.

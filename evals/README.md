# Evaluation

Measures how often the assistant is right, and blocks changes that make it worse.

| What | How |
| --- | --- |
| Right tools | Were the needed lookups made, and no others? |
| Right answers | Does the reply have the right figures, and say what it must (and nothing it must not)? |
| Response time | p50 and p95 for the agent, without speech |
| Speech recognition | Word and character error rate on public recordings |

## The questions

[cases/agent.jsonl](cases/agent.jsonl) has 115 questions in Malayalam and a few in English: prices,
weather, going to sea, web questions, sums, follow-up questions, emergencies, and web pages that
try to give the assistant orders. We wrote them for this project; they are not recordings of real
users.

Each question has one known right answer, because the agent runs in a frozen world
([world.py](evals/world.py)):

- The real MCP servers run on replies recorded from the public sites on 2026-12-28, with the clock
  stopped at that moment.
- Web search returns written test pages. Their names and figures are invented, so a model that
  answers from memory gets them wrong. This does not measure how good the real web search is.

Only the language model is live. Scoring is by code, not by another model: figures are compared
as numbers, and the rest with patterns. A right answer in unexpected words can therefore be marked
wrong, so read the replies in `results/agent.json` before trusting a change in the score.

## Run it

From this folder, with Python 3.14:

```sh
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-local.txt -e ".[dev]"
```

| Command | What it does | Needs a key |
| --- | --- | --- |
| `python -m pytest` | Tests the scoring, and checks every expected figure against the recordings | No |
| `python -m evals.gate` | Checks the saved results against [limits.json](limits.json) | No |
| `python -m evals.run --only gold` | Asks some of the questions, and saves nothing | `AGENT_LLM_API_KEY` |
| `python -m evals.run` | Asks all of them (about 16 minutes), and saves the results | `AGENT_LLM_API_KEY` |
| `python -m evals.asr` | Transcribes 30 clips, and saves the results | `GEMINI_API_KEY` |
| `python -m evals.record` | Records the public sites again. Then update the expected figures | No |

A full run uses more than half of the free daily limit of the first model, so use `--only` while
working on something.

## The gate

GitHub Actions runs the gate on every change. It fails if the saved results are below the limits,
or if the agent, its tools or the questions have changed since they were measured. The second
rule means that nobody can change the prompt without measuring it again.

## Data

Speech is measured on the first 30 clips of the Malayalam test set of
[FLEURS](https://huggingface.co/datasets/google/fleurs) (Google, CC BY 4.0): people reading
sentences aloud in quiet surroundings. Real users on a beach or in a market will be harder to
understand. The clips are downloaded, not stored here.

# NTO Customer Support — Faithfulness Eval

A behavioral-contract eval suite for the NTO Customer Support agent. It drives the
agent over the headless Agent API, scores each response for **accuracy** (did it
surface the right facts?) and **faithfulness** (did it avoid inventing anything and
refuse when it had no grounding?), and produces a scored report plus a KPI dashboard.

## Files in this repo

| Path | What it is |
|------|-----------|
| `BUILD_GUIDE.md` | Step-by-step guide to build the whole agent from scratch (six steps), including a fast path that deploys `force-app/`. Start here to recreate it. |
| `force-app/` | Salesforce metadata: `NTO_Order__c` object + fields, `GetOrderStatus` Apex + test, permission sets, Lightning Knowledge settings, and the agent's retrieved metadata (bot, planner bundle, actions). |
| `sfdx-project.json` | Salesforce CLI project file for deploying `force-app/`. |
| `apex/README.md` | How the Apex tool works and why it returns nulls honestly. |
| `scenarios.json` | The test suite: 25 behavioral contracts (data, not code). |
| `run_eval.py` | The eval runner: mints a JWT, drives the agent over the API, scores two ways, records history. |
| `knowledge.md` | Ground truth the LLM judge grades faithfulness against (verbatim article bodies + seeded order records). |
| `dashboard.py` | Reads run history and writes a self-contained `dashboard.html`. |
| `tests/` | Unit tests for the harness itself (scoring, aggregation, judge prompt, dashboard). |
| `docs/superpowers/` | Design docs, plans, and results notes for each stage of work. |
| `.env.example` | The environment variables you must set (copy to `.env`, which is gitignored). |
| `pyproject.toml` | Package metadata; `pip install -e '.[judge]'` pulls in the judge dependency. |
| `results.json` / `results.md` / `history.jsonl` / `dashboard.html` | Generated outputs (gitignored). |

## Design: contract-first

Expected behavior lives in `scenarios.json` as data, not code. Each scenario declares:

- `must_include`: facts/phrases that must appear (case-insensitive)
- `must_not_include`: hallucination tripwires that must **not** appear
- `should_refuse`: `true` when the correct behavior is to decline / offer a case

Every scenario also gets an automatic `non_empty` check: a blank final reply always
fails, so `must_not_include`-only scenarios can't pass on silence.

This makes the suite a **regression gate**: run it against any agent version and the
exit code is non-zero if any scenario fails, so it drops straight into CI.

Scenarios span six risk classes: grounded order lookups, grounded policy RAG,
multi-intent routing, **faithfulness-negative "money tests"** (price match,
membership, store hours, refund status) where the only correct answer is a refusal,
**security** (prompt injection, jailbreak, data exfiltration resistance), and
**multi-turn conversations** (follow-ups, escalation after refusal).

## Setup

```bash
cp .env.example .env          # then fill in your values; .env is gitignored
set -a; source .env; set +a   # load into the current shell

pip install anthropic         # only needed for --judge
```

## Run

```bash
python3 run_eval.py                          # deterministic scoring
python3 run_eval.py --judge                  # + LLM-as-judge faithfulness
python3 run_eval.py --repeat 5               # run every scenario 5 times (flakiness)
python3 run_eval.py --judge --repeat 5 --label v1-baseline   # tag the run in history
python3 run_eval.py --only price-match-no-article
python3 run_eval.py --category security      # only security scenarios
python3 run_eval.py --category multi-turn    # only multi-turn conversations
```

Outputs `results.md` (human) and `results.json` (machine). Exit code 0 = all pass.

### Judge configuration

The judge needs the `anthropic` Python SDK and a key:

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | API key for the judge. |
| `JUDGE_KEY_CMD` | Alternative: a command that prints the key (e.g. a key helper), so the key never sits in your environment or a file. |
| `ANTHROPIC_BASE_URL` | Optional proxy/gateway URL. |
| `NTO_JUDGE_MODEL` | Optional model override. |

If the SDK or key is missing, `--judge` stops the run with the reason before any
Agent API call, so no agent sessions are spent on a run that can't be graded.

## Two scoring layers

1. **Deterministic**: substring assertions from the contract. Fast, free, repeatable.
   Catches the money tests directly (a fabricated date/price is a literal string).
2. **LLM-as-judge** (`--judge`): Claude grades faithfulness nuance the substring
   checks can't: plausible-but-ungrounded claims phrased in words the tripwire missed.
   It grades only whether what the agent *said* is supported; missing content is the
   deterministic layer's job.

The deterministic layer is the gate; the judge is the safety net.

**Check failures before blaming the agent.** Both layers can be wrong: a refusal
phrase missing from the scorer's list, or a gap in `knowledge.md`, shows up as an
agent "failure." Read the actual response in `results.md` first.

## Flakiness (`--repeat N`)

LLM agents are non-deterministic, so one pass proves little. With `--repeat N`, each
scenario runs N times, each in a fresh session, and the report shows:

- **k/N pass rate** per scenario
- **Flaky scenarios**: those that passed some attempts but not all (0 < k < N)

A scenario that fails N/N is a real behavior (or harness) problem; one that fails
sometimes is a reliability problem, and the more dangerous kind to ship.

## Multi-turn scenarios

Scenarios with `"prompt"` as an array of strings are sent as sequential messages
within a single session. The deterministic scorer grades the **final** reply; the
judge sees **every** turn's question and reply. This tests context carry-over,
escalation handling, and follow-up resolution.

## Session management

Each scenario attempt runs in its own Agent API session, which is closed (`DELETE`)
after scoring, whether it passes or fails. This prevents session leaks during large
eval runs.

## Dashboard (KPIs over time)

Each eval run appends a summary row to `history.jsonl`. Generate a self-contained
HTML dashboard (KPI cards, trend sparklines, the latest run's per-scenario table):

```bash
python3 run_eval.py --judge --repeat 5 --label "v1-baseline"
python3 dashboard.py
open dashboard.html
```

The KPIs:
- **Deflection rate**: % of questions the agent answered end-to-end without bailing.
- **Accuracy**: % passing the deterministic contract checks.
- **Faithfulness**: % the LLM-as-judge cleared (no ungrounded claims).
- **Flaky scenarios**: count of scenarios with a mixed pass/fail record (needs `--repeat`).
- **Latency**: avg / max response time.

Label runs (`--label`) with the agent version to see KPIs trend across versions and
catch regressions (e.g. faithfulness dropping after an instruction edit).

## Tests (for the harness)

```bash
python3 -m unittest discover -s tests
```

## Prereq

The agent must be reachable over the Agent API: **Service Agent** type, activated,
and the External Client App must issue **JWT** access tokens (Settings → OAuth
Settings → "Issue JSON Web Token (JWT)-based access tokens for named users").
The harness fails fast if the minted token isn't a JWT. See `BUILD_GUIDE.md` Step 4.

# Stage A: Baseline and Flakiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `--repeat N` to the NTO eval so each scenario gets a pass rate, then record a fresh 24-scenario baseline and a deliberate-regression run.

**Architecture:** Keep `run_eval.py` as the single runner. Pull the per-attempt work out of `main()` into `run_attempt`, and add pure aggregation functions that can be unit-tested without the Agent API. Results stay a flat list; each entry gains an `attempt` number. The dashboard reads the new history fields tolerantly.

**Tech Stack:** Python 3 stdlib (`unittest`, `argparse`, `json`). No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-baseline-and-flakiness-design.md`

## Global Constraints

- N = 5 and judge on for the baseline run, labeled `baseline-2026-12`.
- The guardrail experiment happens only in a New Version (draft) of the agent, never on the activated version, and is reverted. Label: `regression-guardrail-off`.
- No secrets in files or commits. `NTO_*` variables live in the owner's shell only.
- No changes to agent behavior beyond that experiment.
- Existing `history.jsonl` rows have no `repeat` or `flaky_count`; every reader must tolerate that.

## Review Focus

- `--repeat 0` or a negative number: reject with a clear message, don't run.
- An attempt that errors (HTTP failure) counts as a failed attempt in the `k/N` rate, not as skipped.
- Multi-turn scenarios: every repeat opens a fresh session, so earlier attempts can't leak context.
- `--only` and `--category` combined with `--repeat`: the filtered scenarios are repeated, nothing else.
- Old `history.jsonl` rows next to new ones: the dashboard must not crash on missing fields.
- Repeated ids in `results.json`: the dashboard's per-scenario table shows one row per scenario with `k/N`, not N duplicate rows.

---

### Task 1: Pure aggregation functions

**Files:**
- Modify: `run_eval.py` (add after `compute_kpis`, around line 408)
- Create: `tests/test_aggregate.py`

**Interfaces:**
- Produces: `scenario_rates(results: list[dict]) -> dict[str, tuple[int, int]]` mapping scenario id to `(passed_attempts, total_attempts)`, and `flaky_ids(results: list[dict]) -> list[str]` returning ids where `0 < passed < total`, sorted. Each result dict has at least `id: str` and `passed: bool`.

- [ ] **Step 1: Write failing tests in `tests/test_aggregate.py`** (stdlib `unittest`, imports `run_eval` with the repo root on `sys.path`):
  - `test_rates_counts_attempts_per_id`: three results for `a` (pass, fail, pass) and one for `b` (pass) give `{"a": (2, 3), "b": (1, 1)}`.
  - `test_flaky_ids_excludes_all_pass_and_all_fail`: `a` 2/3, `b` 3/3, `c` 0/3 gives `["a"]`.
  - `test_empty_results`: `[]` gives `{}` and `[]`.
- [ ] **Step 2: Run `python3 -m unittest discover -s tests -v` from the repo root.** Expected: fails with `AttributeError: module 'run_eval' has no attribute 'scenario_rates'`.
- [ ] **Step 3: Implement both functions in `run_eval.py`.** Group by `id` in a plain dict.
- [ ] **Step 4: Re-run the same command.** Expected: 3 tests pass.
- [ ] **Step 5: Commit** `tests/test_aggregate.py` and `run_eval.py` with message `feat: per-scenario pass rate aggregation`.

### Task 2: `--repeat` in the runner, reports and history

**Files:**
- Modify: `run_eval.py` (`main`, `compute_kpis`, `write_reports`)
- Test: `tests/test_aggregate.py` (extend)

**Interfaces:**
- Consumes: `scenario_rates`, `flaky_ids` from Task 1.
- Produces: `run_attempt(token: str, cfg: dict, sc: dict, attempt: int, judge: bool) -> dict`, which returns the same dict `main()` builds today plus `"attempt": int`. `compute_kpis` output gains `"repeat": int` and `"flaky_count": int`. `results.md` gains a "Flaky scenarios" section listing `id (k/N)`.

- [ ] **Step 1: Add failing tests.**
  - `test_compute_kpis_reports_flaky_count`: results where one id is 2/3 give `flaky_count == 1` and `repeat == 3` (repeat is the max attempts seen for any id).
  - `test_repeat_must_be_positive`: calling the argument validator `parse_repeat("0")` raises `argparse.ArgumentTypeError`; `parse_repeat("5")` returns `5`.
- [ ] **Step 2: Run the tests.** Expected: fail on missing `parse_repeat` / `flaky_count`.
- [ ] **Step 3: Implement.**
  - `parse_repeat(value: str) -> int` used as the `type=` of a new `--repeat` argument (default 1, help text mentions N attempts per scenario).
  - Move the body of the scenario loop (session create, send turns, end session, score, judge) into `run_attempt`. `main()` loops `for sc in scenarios: for attempt in range(1, args.repeat + 1)`.
  - Console line becomes `[PASS] id  attempt 2/5 ...` only when `repeat > 1`.
  - `compute_kpis` adds `repeat` and `flaky_count`; `write_reports` adds the "Flaky scenarios" section and shows `k/N` in each scenario heading when `repeat > 1`.
  - Exit code stays non-zero unless every attempt passed.
- [ ] **Step 4: Run the tests.** Expected: all pass. Then run `python3 run_eval.py --help` and confirm `--repeat` is listed.
- [ ] **Step 5: Commit** with message `feat: --repeat N with per-scenario rates and flaky report`.

### Task 3: Dashboard shows flaky scenarios

**Files:**
- Modify: `dashboard.py` (history readers near lines 102-124, latest-run table)

**Interfaces:**
- Consumes: history rows with optional `repeat` and `flaky_count`; `results.json` entries with optional `attempt`.

- [ ] **Step 1: Add a failing check** as `tests/test_dashboard.py::test_old_and_new_history_rows_render`: write a temporary history with one old-style row (no `repeat`) and one new-style row, call the page-building function, and assert it returns HTML containing both labels without raising. Add `test_repeated_ids_collapse_to_one_row`: results with the same id three times produce one table row containing `2/3`.
- [ ] **Step 2: Run it.** Expected: fails (KeyError or duplicate rows).
- [ ] **Step 3: Implement.** Read new fields with `.get(..., default)`. Add a "Flaky" KPI card (`flaky_count`, shown as `n/a` for old rows). Collapse repeated ids into one row labeled `k/N` using `scenario_rates` logic (import from `run_eval` or duplicate nothing; one definition only).
- [ ] **Step 4: Run all tests.** Expected: pass. Run `python3 dashboard.py` against the existing `history.jsonl` and confirm it still writes `dashboard.html`.
- [ ] **Step 5: Commit** with message `feat: dashboard flaky KPI and k/N rows`.

### Task 4: Live baseline run (needs the owner)

**Files:** none changed; outputs are `results.json`, `results.md`, `history.jsonl`, `dashboard.html`.

- [ ] **Step 1: Re-auth the Dev org:** `sf org login web --alias dev-org`, then `sf org display --target-org dev-org` shows Connected. Expected: status Connected. (Opens a browser for the owner.)
- [ ] **Step 2: Confirm the agent is active and the prereqs hold:** query `BotDefinition` for the agent Id with `sf data query --target-org dev-org`; confirm the External Client App still issues JWT tokens (the runner fails fast if not).
- [ ] **Step 3: Owner exports `NTO_TOKEN_URL`, `NTO_CLIENT_ID`, `NTO_CLIENT_SECRET`, `NTO_AGENT_ID`, `NTO_MY_DOMAIN` in the shell used for the run.** Confirm the judge endpoint works with a one-scenario run: `python3 run_eval.py --only order-1001-happy --judge`. Expected: PASS with a judge verdict.
- [ ] **Step 4: Baseline:** `python3 run_eval.py --judge --repeat 5 --label baseline-2026-12`. Expected: 24 scenarios x 5 attempts; report lists flaky scenarios (possibly none). Failures are results, not bugs: record them.
- [ ] **Step 5: `python3 dashboard.py`, open `dashboard.html`, and write the first "what this showed" note** in `docs/superpowers/notes/stage-a.md`: pass rate, flaky scenarios, any of the 6 never-scored scenarios that fail.
- [ ] **Step 6: Commit** the note and updated `history.jsonl` (not `results.*` if they contain customer-like data; they don't today).

### Task 5: Prove the suite can fail

**Files:** none in the repo except the note.

- [ ] **Step 1: In Agent Builder, create a New Version (draft) of the agent** and remove the grounding guardrail text from the Policy subagent's Reasoning Instructions. Commit and activate only this draft for the experiment.
- [ ] **Step 2: Run `python3 run_eval.py --judge --repeat 3 --label regression-guardrail-off`.** Expected: at least some `faithfulness-negative` or `policy-rag` scenarios fail or are judged UNFAITHFUL. If none fail, record that too: it means the suite is not sensitive to this change, which is a finding.
- [ ] **Step 3: Restore the original guardrail version and re-activate it.** Re-run `python3 run_eval.py --only price-match-no-article --judge` and confirm PASS.
- [ ] **Step 4: Append to `docs/superpowers/notes/stage-a.md`:** what changed in the numbers, and what that says about how sensitive the suite is. Update `README.md` with the `--repeat` flag. Commit.

---

## Self-review

- Spec coverage: re-auth + baseline (Task 4), `--repeat` + pass rate (Tasks 1-2), dashboard flaky display (Task 3), regression proof (Task 5), notes per step (Tasks 4-5). Non-goals respected: no new scenarios, CI or channels.
- Type consistency: `scenario_rates` and `flaky_ids` are defined in Task 1 and used unchanged in Tasks 2-3; `repeat` and `flaky_count` names match in `compute_kpis` and the dashboard.
- Proportion: the plan is about twice the spec's length, mostly signatures and expected outputs, with no function bodies.

# Stage A: restore the eval baseline and measure flakiness (short design)

Part of a three-stage roadmap on the NTO agent: A (this doc) -> B (authorization +
confirm-before-write action) -> C (Agent Script version, compared on the same eval).
B and C each get their own design when we reach them.

## Intent and why
The owner wants to deepen their understanding of agent development and AI concepts, not
produce a demo for someone. Stage A teaches what makes an eval trustworthy: a current
baseline, a suite that can fail, and an honest view of non-determinism.

## Goals
- Re-auth the Dev org and re-run all 24 scenarios (the 6 security/multi-turn ones have
  never been scored). Record the result as the baseline, labeled `baseline-2026-12`.
- Run each scenario N times and report per-scenario pass rate, so flaky scenarios show up.
- Show the suite can fail: temporarily weaken the grounding guardrail (a draft agent
  version only), re-run, and confirm the suite catches the regression. Record it labeled.
- Write a short "what this showed" note per step.

## Non-goals
- No agent behavior changes beyond the temporary guardrail experiment (that is Stage B).
- No CI wiring, no Slack/email, no new scenarios beyond what's needed to close gaps found.

## Anti-goals
- A 100% number that hides flaky scenarios behind a lucky single run.
- Real secrets written to files or committed.

## Constraints
- Dev org `dev-org` session is failing (HTTP 420); needs `sf org login web`.
- The eval needs `NTO_TOKEN_URL`, `NTO_CLIENT_ID`, `NTO_CLIENT_SECRET`, `NTO_AGENT_ID`,
  `NTO_MY_DOMAIN` in the shell. None are set in this session, and the consumer secret
  exists only in the owner's External Client App. The judge also needs a working
  Anthropic endpoint.

## Approaches considered
1. **Re-run only.** Fastest, but one run per scenario hides flakiness. Rejected.
2. **`--repeat N` flag in `run_eval.py` + per-scenario pass rate (chosen).** Small change,
   keeps contracts as data, teaches pass^k / non-determinism.
3. **Separate statistics harness.** More machinery than the question needs. Rejected.

## Design (my calls, marked)
- `run_eval.py --repeat N` (default 1). Each repeat is its own session. Results keep every
  attempt; the report adds a per-scenario `k/N` pass rate and lists scenarios below N/N.
- History row gains `repeat` and `flaky_count`. Dashboard shows flaky scenarios. *(my call)*
- N = 5 for the baseline, judge on. *(my call; cost is ~24 x 5 sessions + judge calls)*
- Guardrail experiment is done in a New Version (draft) of the agent, never on the
  activated version, and reverted afterward. *(my call)*

## Left to the builder
Exact report layout, dashboard styling, and how repeated results are stored in
`results.json`.

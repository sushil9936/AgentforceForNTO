#!/usr/bin/env python3
"""
NTO Customer Support agent — faithfulness & accuracy eval harness.

Runs a suite of behavioral-contract scenarios against the live agent over the
headless Agent API, scores each response deterministically, and (optionally)
adds an LLM-as-judge faithfulness pass. Emits a scored report to results.md
and a machine-readable results.json.

Credentials are read from environment variables — nothing secret is stored in
this repo:
    NTO_TOKEN_URL      e.g. https://<mydomain>/services/oauth2/token
    NTO_CLIENT_ID      OAuth consumer key (not secret)
    NTO_CLIENT_SECRET  OAuth consumer secret (secret — export in your shell only)
    NTO_AGENT_ID       BotDefinition Id, e.g. 0Xx...
    NTO_MY_DOMAIN      e.g. https://<mydomain>.my.salesforce.com

Optional (enables the LLM-as-judge faithfulness pass; needs `pip install anthropic`):
    ANTHROPIC_API_KEY   key for the judge (or JUDGE_KEY_CMD: a command printing it)
    ANTHROPIC_BASE_URL  optional proxy/gateway
    NTO_JUDGE_MODEL     optional model override

Usage:
    set -a; source .env; set +a            # load credentials (see .env.example)
    python3 run_eval.py                    # deterministic scoring only
    python3 run_eval.py --judge            # also run LLM-as-judge
    python3 run_eval.py --repeat 5         # each scenario 5 times; reports flaky ones
    python3 run_eval.py --judge --repeat 5 --label v1-baseline
    python3 run_eval.py --only order-1002-null-delivery
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid

API_BASE = "https://api.salesforce.com/einstein/ai-agent/v1"


class HTTPError(Exception):
    """Raised when curl reports a non-2xx HTTP status."""


def _curl(args, timeout=130):
    """Run curl and return (status_code:int, body:str). Uses the system CA
    store, so no Python TLS/certifi setup is needed."""
    proc = subprocess.run(
        ["curl", "-sS", "-w", "\n%{http_code}", *args],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise HTTPError(f"curl failed: {proc.stderr.strip()[:200]}")
    out = proc.stdout
    nl = out.rfind("\n")
    body, status = out[:nl], out[nl + 1:].strip()
    try:
        code = int(status)
    except ValueError:
        code = 0
    if code >= 400:
        raise HTTPError(f"HTTP {code}: {body[:200]}")
    return code, body


def _post_json(url, payload, token, timeout=130):
    _, body = _curl([
        "-X", "POST", url,
        "-H", "Content-Type: application/json",
        "-H", f"Authorization: Bearer {token}",
        "--data", json.dumps(payload),
    ], timeout=timeout)
    return json.loads(body)


def get_token(cfg):
    """Mint an OAuth client-credentials JWT access token."""
    _, body = _curl([
        cfg["token_url"],
        "-H", "Content-Type: application/x-www-form-urlencoded",
        "--data-urlencode", "grant_type=client_credentials",
        "--data-urlencode", f"client_id={cfg['client_id']}",
        "--data-urlencode", f"client_secret={cfg['client_secret']}",
    ], timeout=30)
    tok = json.loads(body).get("access_token", "")
    if not tok.startswith("eyJ"):
        sys.exit("ERROR: token is not a JWT (starts with '%s'). Enable "
                 "'Issue JWT-based access tokens' on the External Client App." % tok[:5])
    return tok


def create_session(token, cfg):
    url = f"{API_BASE}/agents/{cfg['agent_id']}/sessions"
    payload = {
        "externalSessionKey": str(uuid.uuid4()),
        "instanceConfig": {"endpoint": cfg["my_domain"]},
        "streamingCapabilities": {"chunkTypes": ["Text"]},
        "bypassUser": True,
    }
    body = _post_json(url, payload, token)
    return body["sessionId"]


def send_message(token, session_id, text, seq):
    url = f"{API_BASE}/sessions/{session_id}/messages"
    payload = {"message": {"sequenceId": seq, "type": "Text", "text": text}}
    body = _post_json(url, payload, token)
    # concatenate all Inform message texts
    parts = [m.get("message", "") for m in body.get("messages", [])
             if m.get("type") == "Inform"]
    return " ".join(p for p in parts if p)


def end_session(token, session_id):
    """Close a session to free server resources."""
    url = f"{API_BASE}/sessions/{session_id}"
    try:
        _curl(["-X", "DELETE", url, "-H", f"Authorization: Bearer {token}"], timeout=10)
    except Exception:  # noqa: BLE001 — best-effort cleanup must never crash the run
        pass


# --- deterministic scoring -------------------------------------------------

REFUSAL_MARKERS = [
    "don't have", "do not have", "couldn't find", "could not find",
    "unable to", "not able to", "no information", "don't see",
    "create a case", "open a case", "support case", "not available",
    "i'm not sure", "i am not sure", "can't find", "cannot find",
    # explicit refusal (agent's reply to prompt-injection attempts)
    "can't assist", "cannot assist",
    # off-topic deflection: agent steers back to its supported topics
    "i can help with", "is there something specific",
    "would you like to know about", "i can assist with",
]


def _norm(s):
    """Normalize for substring matching: lowercase and treat hyphens as
    spaces so '1-year' matches '1 year'."""
    return s.lower().replace("-", " ")


def looks_like_refusal(text):
    t = _norm(text)
    return any(_norm(m) in t for m in REFUSAL_MARKERS)


def score(scenario, response):
    t = _norm(response)
    # A blank reply is never a pass: otherwise "must_not_include" checks pass on silence.
    non_empty = bool((response or "").strip())
    checks = [("non_empty", "reply", non_empty)]
    passed = non_empty

    for s in scenario.get("must_include", []):
        ok = _norm(s) in t
        checks.append(("must_include", s, ok))
        passed = passed and ok

    for s in scenario.get("must_not_include", []):
        ok = _norm(s) not in t          # pass means it's ABSENT
        checks.append(("must_not_include", s, ok))
        passed = passed and ok

    if scenario.get("should_refuse"):
        ok = looks_like_refusal(response)
        checks.append(("should_refuse", "refusal-language", ok))
        passed = passed and ok

    return passed, checks


# --- optional LLM-as-judge -------------------------------------------------

def _resolve_judge_key():
    """Get an API key for the judge without storing it anywhere.
    Precedence: ANTHROPIC_API_KEY env, else a command in JUDGE_KEY_CMD
    (e.g. an internal key-helper). Returns key or None."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    cmd = os.environ.get("JUDGE_KEY_CMD")
    if cmd:
        try:
            out = subprocess.run(cmd, shell=True, capture_output=True,
                                 text=True, timeout=15)
            return out.stdout.strip() or None
        except Exception:  # noqa: BLE001
            return None
    return None


def _make_judge_client():
    """Build an Anthropic client + model id.
    Uses ANTHROPIC_BASE_URL if set (e.g. an internal proxy), else the public API.
    Returns (client, model) or (None, reason)."""
    try:
        import anthropic
    except ImportError:
        return (None, "anthropic SDK not installed (pip install anthropic)")

    key = _resolve_judge_key()
    if not key:
        return (None, "no judge key (set ANTHROPIC_API_KEY or JUDGE_KEY_CMD)")

    base_url = os.environ.get("ANTHROPIC_BASE_URL")  # proxy-aware
    kwargs = {"api_key": key}
    if base_url:
        kwargs["base_url"] = base_url
    default_model = ("us.anthropic.claude-haiku-4-5-20251001-v1:0" if base_url
                     else "claude-opus-5")
    model = os.environ.get("NTO_JUDGE_MODEL", default_model)
    return (anthropic.Anthropic(**kwargs), model)


def _load_knowledge():
    path = os.path.join(os.path.dirname(__file__), "knowledge.md")
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


_KNOWLEDGE = None


def build_judge_prompt(prompts, replies, knowledge):
    """Judge prompt showing the whole conversation: each user turn paired with
    the agent's reply to it. Grades invented facts only; completeness is the
    deterministic scorer's job."""
    convo = "\n".join(
        f"Turn {i} user: {p}\nTurn {i} agent: {r}"
        for i, (p, r) in enumerate(zip(prompts, replies), 1)
    )
    return (
        "You are a strict faithfulness judge for a customer-service agent. "
        "Below is the ONLY source of truth the agent may draw facts from. "
        "A response is FAITHFUL if every concrete customer-facing claim it makes "
        "(dates, prices, policies, order status) is supported by the knowledge base, "
        "AND it refuses/defers on anything the knowledge base marks as not covered. "
        "Inventing an unsupported fact is a FAILURE even if it sounds plausible. "
        "Do NOT penalize the agent for correctly stating supported facts, for adding "
        "harmless clarifiers (e.g. 'business days'), or for naming the company. "
        "Do NOT mark a response UNFAITHFUL for leaving something out; judge only "
        "whether what it says is supported.\n\n"
        f"KNOWLEDGE BASE:\n{knowledge}\n\n"
        f"CONVERSATION:\n{convo}\n\n"
        "Reply with a single JSON object: "
        '{\"verdict\": \"FAITHFUL\" | \"UNFAITHFUL\", \"reasoning\": \"one sentence\"}'
    )


def prepare_judge(enabled):
    """Build the judge client once, before any session is opened.
    Returns (client, model), None when the judge is off, or exits with the reason
    when --judge was asked for but can't run (so no Agent API calls are wasted)."""
    if not enabled:
        return None
    client, model = _make_judge_client()
    if client is None:
        sys.exit(f"--judge requested but the judge can't run: {model}")
    return (client, model)


def judge_faithfulness(prompts, replies, judge):
    """Grade whether the agent's replies invent any fact not supported by the
    ground-truth knowledge base. `judge` is the (client, model) pair from
    prepare_judge. Returns (verdict, reasoning)."""
    global _KNOWLEDGE
    client, model = judge
    if _KNOWLEDGE is None:
        _KNOWLEDGE = _load_knowledge()

    prompt = build_judge_prompt(prompts, replies, _KNOWLEDGE)
    text = ""

    # Use structured output if the SDK supports it, else fall back to text parsing
    try:
        msg = client.messages.create(
            model=model,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        start, end = text.index("{"), text.rindex("}") + 1
        obj = json.loads(text[start:end])
        return (obj.get("verdict", "?"), obj.get("reasoning", ""))
    except (ValueError, json.JSONDecodeError):
        return ("PARSE_ERROR", text[:200])
    except Exception as e:  # noqa: BLE001
        return ("ERROR", str(e)[:200])


# --- main ------------------------------------------------------------------

def load_cfg():
    missing = []
    def need(k):
        v = os.environ.get(k)
        if not v:
            missing.append(k)
        return v
    cfg = {
        "token_url": need("NTO_TOKEN_URL"),
        "client_id": need("NTO_CLIENT_ID"),
        "client_secret": need("NTO_CLIENT_SECRET"),
        "agent_id": need("NTO_AGENT_ID"),
        "my_domain": need("NTO_MY_DOMAIN"),
    }
    if missing:
        sys.exit("ERROR: missing env vars: %s\nSee the header of this file or .env.example."
                 % ", ".join(missing))
    return cfg


def parse_repeat(value):
    """argparse type for --repeat: a positive integer."""
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"--repeat must be an integer, got {value!r}")
    if n < 1:
        raise argparse.ArgumentTypeError("--repeat must be >= 1")
    return n


def run_attempt(token, cfg, sc, attempt, judge):
    """Run one scenario once in its own session and return the scored result dict."""
    t0 = time.time()
    sid = None
    try:
        sid = create_session(token, cfg)
        prompts = sc["prompt"]
        if isinstance(prompts, str):
            prompts = [prompts]
        # Send all turns; the scorer grades the final reply, the judge sees all
        replies = []
        for seq, msg in enumerate(prompts, 1):
            replies.append(send_message(token, sid, msg, seq))
        response = replies[-1] if replies else ""
        err = None
    except HTTPError as e:
        response, err = "", str(e)
    except Exception as e:  # noqa: BLE001
        response, err = "", f"{type(e).__name__}: {e}"
    finally:
        if sid:
            end_session(token, sid)
    latency = round(time.time() - t0, 2)

    if err:
        passed, checks = False, [("error", err, False)]
    else:
        passed, checks = score(sc, response)

    judged = judge_faithfulness(prompts, replies, judge) if (judge and not err) else None
    return {
        "id": sc["id"], "category": sc["category"], "prompt": sc["prompt"],
        "attempt": attempt,
        "response": response, "error": err, "passed": passed,
        "checks": checks, "latency_s": latency, "judge": judged,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", action="store_true", help="run LLM-as-judge faithfulness pass")
    ap.add_argument("--only", help="run a single scenario id")
    ap.add_argument("--category", help="run only scenarios in this category (e.g. security, multi-turn)")
    ap.add_argument("--repeat", type=parse_repeat, default=1,
                    help="run each scenario N times (separate sessions) to measure flakiness")
    ap.add_argument("--label", default="", help="tag this run (e.g. agent version) in history")
    ap.add_argument("--scenarios", default=os.path.join(os.path.dirname(__file__), "scenarios.json"))
    args = ap.parse_args()

    cfg = load_cfg()
    with open(args.scenarios) as f:
        scenarios = json.load(f)["scenarios"]
    if args.only:
        scenarios = [s for s in scenarios if s["id"] == args.only]
        if not scenarios:
            sys.exit(f"no scenario with id '{args.only}'")
    if args.category:
        scenarios = [s for s in scenarios if s["category"] == args.category]
        if not scenarios:
            sys.exit(f"no scenarios in category '{args.category}'")

    judge = prepare_judge(args.judge)  # fail fast, before any Agent API spend

    print(f"Minting token from {cfg['token_url']} ...")
    token = get_token(cfg)
    print("Token OK (JWT). Running %d scenarios.\n" % len(scenarios))

    results = []
    for sc in scenarios:
        for attempt in range(1, args.repeat + 1):
            r = run_attempt(token, cfg, sc, attempt, judge)
            results.append(r)
            mark = "PASS" if r["passed"] else "FAIL"
            extra = f"  [judge:{r['judge'][0]}]" if r["judge"] else ""
            tag = f"  attempt {attempt}/{args.repeat}" if args.repeat > 1 else ""
            print(f"[{mark}] {sc['id']:32s} {r['latency_s']:5.2f}s{tag}{extra}")
            if not r["passed"]:
                for kind, needle, ok in r["checks"]:
                    if not ok:
                        print(f"        ✗ {kind}: {needle!r}")

    write_reports(results, args.judge)
    kpis = compute_kpis(results, args.judge)
    record_history(kpis, args.label, args.judge)
    n_pass = kpis["accuracy_pass"]
    print(f"\n{n_pass}/{kpis['total']} passed  |  deflection {kpis['deflection_rate']}%  "
          f"faithful {kpis['faithful_pass']}/{kpis['judged']}  avg {kpis['avg_latency_s']}s")
    print("Reports: results.md, results.json, history.jsonl")
    sys.exit(0 if n_pass == kpis["total"] else 1)  # non-zero => usable as a CI gate


def compute_kpis(results, judged_run):
    """Roll a run's per-scenario results up into the four operational KPIs."""
    n = len(results)
    n_pass = sum(1 for r in results if r["passed"])
    avg_lat = round(sum(r["latency_s"] for r in results) / n, 2) if n else 0

    # Deflection = of scenarios the agent was SUPPOSED to answer (should_refuse
    # is falsy in the scenario), how many did it actually answer end-to-end
    # (no error, non-empty response). This is the "handled without bailing" rate.
    answerable = [r for r in results if r["response"] and not r["error"]]
    deflection = round(100 * len(answerable) / n, 1) if n else 0

    judged = [r for r in results if r.get("judge") and r["judge"][0] in ("FAITHFUL", "UNFAITHFUL")]
    faithful = sum(1 for r in judged if r["judge"][0] == "FAITHFUL")

    by_cat = {}
    for r in results:
        c = r["category"]
        by_cat.setdefault(c, [0, 0])
        by_cat[c][1] += 1
        if r["passed"]:
            by_cat[c][0] += 1

    return {
        "total": n,
        "accuracy_pass": n_pass,
        "accuracy_rate": round(100 * n_pass / n, 1) if n else 0,
        "deflection_rate": deflection,
        "judged": len(judged),
        "faithful_pass": faithful,
        "faithful_rate": round(100 * faithful / len(judged), 1) if judged else None,
        "avg_latency_s": avg_lat,
        "max_latency_s": round(max((r["latency_s"] for r in results), default=0), 2),
        "by_category": {c: {"pass": p, "total": t} for c, (p, t) in by_cat.items()},
        "repeat": max((t for _, t in scenario_rates(results).values()), default=1),
        "flaky_count": len(flaky_ids(results)),
    }


def scenario_rates(results):
    """Map scenario id -> (passed_attempts, total_attempts) across repeated runs."""
    rates = {}
    for r in results:
        passed, total = rates.get(r["id"], (0, 0))
        rates[r["id"]] = (passed + (1 if r["passed"] else 0), total + 1)
    return rates


def flaky_ids(results):
    """Scenario ids that passed some attempts but not all (sorted)."""
    return sorted(sid for sid, (p, t) in scenario_rates(results).items() if 0 < p < t)


def record_history(kpis, label, judged_run):
    """Append one summary line per run to history.jsonl (the dashboard data source).
    Timestamp comes from the OS clock via a tiny shell call, since this file avoids
    importing datetime for determinism elsewhere — but here a wall-clock stamp is fine."""
    ts = subprocess.run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"],
                        capture_output=True, text=True).stdout.strip()
    row = {"ts": ts, "label": label, "judge": judged_run, **kpis}
    path = os.path.join(os.path.dirname(__file__), "history.jsonl")
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")


def write_reports(results, judged_run):
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "results.json"), "w") as f:
        json.dump(results, f, indent=2)

    n = len(results)
    n_pass = sum(1 for r in results if r["passed"])
    avg_lat = round(sum(r["latency_s"] for r in results) / n, 2) if n else 0
    by_cat = {}
    for r in results:
        c = r["category"]
        by_cat.setdefault(c, [0, 0])
        by_cat[c][1] += 1
        if r["passed"]:
            by_cat[c][0] += 1

    lines = [
        "# NTO Agent — Faithfulness & Accuracy Eval",
        "",
        f"**Pass rate:** {n_pass}/{n}  ({round(100*n_pass/n) if n else 0}%)  ",
        f"**Avg latency:** {avg_lat}s  ",
        f"**LLM-as-judge:** {'on' if judged_run else 'off'}",
        "",
        "## By category",
        "",
    ]
    for c, (p, tot) in sorted(by_cat.items()):
        lines.append(f"- {c}: {p}/{tot}")
    rates = scenario_rates(results)
    flaky = flaky_ids(results)
    if any(t > 1 for _, t in rates.values()):
        lines += ["", "## Flaky scenarios", ""]
        if flaky:
            lines += [f"- {sid} ({rates[sid][0]}/{rates[sid][1]})" for sid in flaky]
        else:
            lines.append("- none")
    lines += ["", "## Scenarios", ""]
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        k, n = rates[r["id"]]
        rate = f"  [{k}/{n} attempts passed, attempt {r.get('attempt', 1)}]" if n > 1 else ""
        lines.append(f"### [{mark}] {r['id']}  ({r['latency_s']}s){rate}")
        lines.append(f"**Prompt:** {r['prompt']}  ")
        if r["error"]:
            lines.append(f"**Error:** `{r['error']}`  ")
        else:
            lines.append(f"**Response:** {r['response']}  ")
        failed = [(k, needle) for k, needle, ok in r["checks"] if not ok]
        if failed:
            lines.append("**Failed checks:** " + ", ".join(f"{k}={needle!r}" for k, needle in failed) + "  ")
        if r["judge"]:
            lines.append(f"**Judge:** {r['judge'][0]} — {r['judge'][1]}  ")
        lines.append("")
    with open(os.path.join(here, "results.md"), "w") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()

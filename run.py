"""Run a real LangChain + dual MCP integration smoke test, or a live LLM evaluation."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from random import Random
from urllib.parse import urlparse

# No tracing by default; local reports are sufficient.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from engineering.agent import connect_tools, create_model, make_agents, run_question
from engineering.data_pipeline import DATA, ROOT
from engineering.judge import judge
from engineering.mock_provider import local_fixture
from engineering.report import write_outputs


def read_cases(split):
    files = ["dev", "test"] if split == "all" else [split]
    cases = []
    for name in files:
        cases += [json.loads(s) for s in (DATA/f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]
    return cases


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    for name in ("smoke", "eval"):
        s = subs.add_parser(name)
        s.add_argument("--split", default="all" if name=="smoke" else "test", choices=["dev","test","all"])
        s.add_argument("--prompt", default="optimized" if name=="smoke" else "both",
                       choices=["baseline","optimized","both"])
        s.add_argument("--limit", type=int, help="number of questions, not number of model requests")
        s.add_argument("--out", type=Path, help="new output directory to avoid overwriting past runs")
        if name == "eval":
            s.add_argument("--model", default=os.getenv("LLM_MODEL", "qwen-plus"))
            s.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
            s.add_argument("--timeout", type=float, default=100.0)
    ask = subs.add_parser("ask", help="ask one new question with a live model")
    ask.add_argument("question")
    ask.add_argument("--prompt", default="optimized", choices=["baseline","optimized"])
    ask.add_argument("--model", default=os.getenv("LLM_MODEL", "qwen-plus"))
    ask.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
    ask.add_argument("--timeout", type=float, default=100.0)
    return p.parse_args()


def live_key(base_url):
    endpoint = urlparse(base_url)
    if endpoint.scheme != "https" and endpoint.hostname not in {"localhost", "127.0.0.1"}:
        raise SystemExit("Use an HTTPS provider endpoint (HTTP is allowed only for local models).")
    host = endpoint.hostname or ""
    is_dashscope = host == "dashscope.aliyuncs.com" or host.endswith(".maas.aliyuncs.com") or host.endswith(".dashscope.aliyuncs.com")
    key = os.getenv("LLM_API_KEY") or (os.getenv("DASHSCOPE_API_KEY") if is_dashscope else None)
    if not key:
        if not sys.stdin.isatty():
            raise SystemExit("Set the API key in your own terminal environment.")
        key = getpass(f"API key for {base_url} (hidden input): ").strip()
    if not key:
        raise SystemExit("No API key. Run smoke for free offline integration checks.")
    return key


async def ask_one(opts):
    key = live_key(opts.base_url)
    model = create_model(api_key=key, base_url=opts.base_url, model=opts.model)
    async with connect_tools() as tools:
        agent = make_agents(model, tools, [opts.prompt])[opts.prompt]
        r = await run_question(agent, opts.question, timeout=opts.timeout)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 2 if r["error"] else 0


async def evaluate(opts):
    mock = opts.command == "smoke"
    if opts.limit is not None and opts.limit <= 0:
        raise SystemExit("--limit must be positive")
    cases = read_cases(opts.split)
    if opts.limit:
        cases = cases[:opts.limit]
    prompts = ["baseline","optimized"] if opts.prompt == "both" else [opts.prompt]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = opts.out or ROOT/"results"/("local_smoke" if mock else "live")/stamp
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"Output directory already contains files: {out}")
    out.mkdir(exist_ok=True, parents=True)
    # Never write API key to logs, metadata, source files or child process arguments.
    if mock:
        context, key, model_name = local_fixture(), "local-fixture-no-secret", "scripted-fixture-v1"
    else:
        model_name = opts.model
        key = live_key(opts.base_url)
        context = nullcontext(opts.base_url)
        print(f"LIVE API: {len(cases)} questions × {len(prompts)} prompts; each agent may make multiple model requests.")
        print("Use --split dev --limit 2 for a small paid trial first.", flush=True)
    meta = {
        "mode": "mock_integration" if mock else "live_llm", "model": model_name, "split": opts.split,
        "seed": 42, "temperature": 0, "planned_cases": len(cases),
        "planned_runs": len(cases)*len(prompts), "prompts": prompts,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    rows=[]; rng=Random(42)
    # Keep test cases paired; randomize A/B order for each case to mitigate order bias.
    with context as base_url:
        model = create_model(api_key=key, base_url=base_url, model=model_name)
        async with connect_tools() as tools:
            print("MCP discovered:", ", ".join(sorted(t.name for t in tools)), flush=True)
            agents = make_agents(model, tools, prompts)
            with (out/"traces.jsonl").open("w", encoding="utf-8") as log:
                aborted=False; errors_in_row=0
                for case in cases:
                    order = list(prompts)
                    rng.shuffle(order)
                    for variant in order:
                        res = await run_question(agents[variant], case["question"],
                                                 timeout=opts.timeout if not mock else 30)
                        score = judge(case, res["answer"], res["trace"], error=res["error"])
                        entry = {"case_id":case["id"],"part":case["part"],"split":case["split"],
                                 "kind":case["kind"],"question":case["question"],"prompt":variant,
                                 "expected":case["expected"],**res,"scores":score}
                        rows.append(entry)
                        log.write(json.dumps(entry,ensure_ascii=False, allow_nan=False)+"\n");log.flush()
                        errors_in_row = errors_in_row + 1 if res["error"] else 0
                        print(f"{len(rows):02}/{meta['planned_runs']} {case['id']} {variant}: "
                              f"{'PASS' if score['strict_success'] else 'FAIL'}"
                              f" ({res['error'] or ','.join(score['failure_reasons']) or 'ok'})", flush=True)
                        error = res.get("error") or ""
                        if not mock and ("HTTP 401" in error or "HTTP 403" in error or errors_in_row>=3):
                            print("Stopping after authorization/connection failures; check API settings.", flush=True)
                            aborted=True; break
                    if aborted: break
    summary=write_outputs(out, rows, meta)
    print("Report:", (out/"REPORT.md").resolve())
    print("Completed:",summary["complete"], "No execution errors:",summary["no_execution_errors"])
    return 0 if summary["complete"] and summary["no_execution_errors"] and (not mock or all(r["scores"]["strict_success"] for r in rows)) else 2


def main():
    opts=parse_args()
    return asyncio.run(ask_one(opts) if opts.command == "ask" else evaluate(opts))


if __name__=="__main__":
    raise SystemExit(main())

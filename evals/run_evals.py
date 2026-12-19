"""Run the job ad eval: analyze every case with a real model and grade the answers.

Usage (from the repo root, inside the venv):
    python -m evals.run_evals --variant baseline --model claude-haiku-5-5 --reps 3
    python -m evals.run_evals --variant v1 --model claude-sonnet-5-5 --tag trap
    python -m evals.run_evals --summary

Calls the real API and spends credits. The --budget cap (default $0.70) counts
the spend of every variant already in evals/results/, and the run stops before
a call that could go past it.
"""

import argparse
import json
import math
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Lock

import anthropic

from app.analysis import SYSTEM_PROMPT, AnalysisError, analyze_job_ad
from evals.grading import grade

EVALS_DIR = Path(__file__).parent
RESULTS_DIR = EVALS_DIR / "results"
PROFILE = (EVALS_DIR.parent / "profile.example.md").read_text(encoding="utf-8")

# USD per million tokens (first-party API). Cache reads are 0.1x input, writes 1.25x.
PRICES = {
    "claude-haiku-5-5": {"in": 0.10, "out": 0.50},
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00},
}


class RecordingClient:
    """Wraps the real client and keeps the last raw response.

    analyze_job_ad only returns the parsed analysis; the eval also needs
    usage (for cost), stop_reason and the model that actually answered.
    Same idea as the FakeLLMClient in the tests: same shape, extra behaviour.
    """

    def __init__(self, client: anthropic.Anthropic):
        self.client = client
        self.messages = self
        self.last_response = None

    def parse(self, **kwargs):
        self.last_response = self.client.messages.parse(**kwargs)
        return self.last_response


def cost_usd(model: str, usage: dict) -> float:
    price = PRICES[model]
    tokens_in = (
        usage["input_tokens"]
        + 1.25 * usage.get("cache_creation_input_tokens", 0)
        + 0.1 * usage.get("cache_read_input_tokens", 0)
    )
    return (tokens_in * price["in"] + usage["output_tokens"] * price["out"]) / 1_000_000


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def total_spent() -> float:
    """Spend of every call already made, in every variant (failed calls included)."""
    spent = 0.0
    for path in RESULTS_DIR.glob("*/*.jsonl"):
        for row in read_jsonl(path):
            if row.get("usage") and row.get("model") in PRICES:
                spent += cost_usd(row["model"], row["usage"])
    return spent


def usage_dict(response) -> dict:
    u = response.usage
    return {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_creation_input_tokens": u.cache_creation_input_tokens or 0,
        "cache_read_input_tokens": u.cache_read_input_tokens or 0,
    }


def run_case(client: anthropic.Anthropic, case: dict, model: str, rep: int) -> tuple[str, dict]:
    """Analyze one case once. Returns ("result", row) or ("error", row)."""
    recorder = RecordingClient(client)
    base = {"prompt_id": case["id"], "rep": rep, "tags": case["tags"]}
    start = time.monotonic()
    try:
        analysis = analyze_job_ad(recorder, case["job_ad"], PROFILE, model=model)
    except AnalysisError as error:
        # The model answered but not with an analysis (max_tokens, refusal...).
        response = recorder.last_response
        failure = "refusal" if response.stop_reason == "refusal" else "truncated"
        return "error", {**base, "failure": failure, "detail": str(error),
                         "model": response.model, "usage": usage_dict(response)}
    except anthropic.APITimeoutError as error:
        return "error", {**base, "failure": "timeout", "detail": str(error)}
    except anthropic.APIError as error:
        return "error", {**base, "failure": "api_error", "detail": str(error)}
    latency = time.monotonic() - start

    response = recorder.last_response
    if not response.model.startswith(model):
        return "error", {**base, "failure": "model_mismatch", "detail": response.model,
                         "model": response.model, "usage": usage_dict(response)}

    output = analysis.model_dump(mode="json")
    row = {
        **base,
        "prompt": case["job_ad"],
        "expected": case["expected_fit"],
        "output": output,
        "grade": grade(case, analysis),
        "status": "ok",
        "stop_reason": response.stop_reason,
        "model": response.model,
        "usage": usage_dict(response),
        "latency_s": round(latency, 2),
    }
    return "result", row


def write_trace(variant_dir: Path, case: dict, row: dict) -> None:
    trace = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"<candidate_profile>\n{PROFILE}\n</candidate_profile>\n\n"
                                    f"<job_ad>\n{case['job_ad']}\n</job_ad>"},
        {"role": "assistant", "content": json.dumps(row["output"], indent=2, ensure_ascii=False)},
    ]
    path = variant_dir / "traces" / f"{case['id']}_rep{row['rep']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")


def run(args: argparse.Namespace) -> None:
    cases = json.loads((EVALS_DIR / "cases.json").read_text(encoding="utf-8"))
    if args.tag:
        cases = [c for c in cases if args.tag in c["tags"]]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    variant_dir = RESULTS_DIR / args.variant
    variant_dir.mkdir(parents=True, exist_ok=True)
    results_path, errors_path = variant_dir / "results.jsonl", variant_dir / "errors.jsonl"

    # Resume: skip every (case, rep) that already has a result.
    done = {(r["prompt_id"], r["rep"]) for r in read_jsonl(results_path)}
    todo = [(c, rep) for rep in range(args.reps) for c in cases if (c["id"], rep) not in done]
    print(f"{len(todo)} calls to make on {args.model} ({len(done)} already done)")

    client = anthropic.Anthropic(timeout=args.timeout_s, max_retries=3)
    lock = Lock()
    spent = total_spent()
    # Until a call of this model is measured, assume a pessimistic cost per call;
    # after that, use the most expensive call measured so far.
    worst_call = {"claude-haiku-5-5": 0.01, "claude-sonnet-5-5": 0.08}[args.model]
    measured = False

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        running = {}
        while todo or running:
            # Start calls while there is room, keeping enough budget for those in flight.
            while todo and len(running) < args.workers:
                if spent + (len(running) + 1) * worst_call > args.budget:
                    print(f"Budget stop: ${spent:.4f} spent, cap ${args.budget:.2f}")
                    todo = []
                    break
                case, rep = todo.pop(0)
                running[pool.submit(run_case, client, case, args.model, rep)] = case
            if not running:
                break
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                case = running.pop(future)
                kind, row = future.result()
                with lock:
                    if row.get("usage"):
                        call_cost = cost_usd(args.model, row["usage"])
                        spent += call_cost
                        worst_call = max(call_cost, worst_call) if measured else call_cost
                        measured = True
                    path = results_path if kind == "result" else errors_path
                    with path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    if kind == "result":
                        write_trace(variant_dir, case, row)
                        done.add((row["prompt_id"], row["rep"]))
                print(f"  {row['prompt_id']} rep{row['rep']}: "
                      f"{row['output']['fit'] if kind == 'result' else row['failure']}"
                      f"  (total spent ${spent:.4f})")

    summarize()


def mean_ci(values: list[float]) -> tuple[float, float]:
    """Mean and 95% confidence half-width (normal approximation)."""
    n = len(values)
    mean = sum(values) / n
    if n < 2:
        return mean, float("nan")
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    return mean, 1.96 * sd / math.sqrt(n)


def summarize() -> None:
    if not RESULTS_DIR.exists():
        print("No results yet.")
        return
    for variant_dir in sorted(p for p in RESULTS_DIR.iterdir() if p.is_dir()):
        rows = read_jsonl(variant_dir / "results.jsonl")
        errors = read_jsonl(variant_dir / "errors.jsonl")
        if not rows:
            continue
        by_case: dict[str, list[dict]] = {}
        for r in rows:
            by_case.setdefault(r["prompt_id"], []).append(r)
        # Average the reps of each case first, so a case with 3 reps counts once.
        per_case = {m: [sum(r["grade"][m] for r in rs) / len(rs) for rs in by_case.values()]
                    for m in ("fit_correct", "skills_clean", "skills_found", "costly_error")}
        acc, ci = mean_ci(per_case["fit_correct"])
        multi = [rs for rs in by_case.values() if len(rs) > 1]
        stable = sum(len({r["output"]["fit"] for r in rs}) == 1 for rs in multi)
        cost = sum(cost_usd(r["model"], r["usage"]) for r in rows)
        latency = sum(r["latency_s"] for r in rows) / len(rows)

        print(f"\n== {variant_dir.name}: {rows[0]['model']}, {len(by_case)} cases, {len(rows)} answers"
              f", {len(errors)} errors")
        print(f"  Verdict right:      {acc:.0%} ± {ci:.0%}")
        print(f"  No fake skills:     {sum(per_case['skills_clean']) / len(by_case):.0%}")
        print(f"  Real skills found:  {sum(per_case['skills_found']) / len(by_case):.0%}")
        print(f"  Costly errors:      {sum(r['grade']['costly_error'] for r in rows):.0f} answers")
        if multi:
            print(f"  Same verdict in every rep: {stable}/{len(multi)} cases")
        print(f"  Cost: ${cost:.4f} total, ${cost / len(rows):.5f} per analysis; "
              f"latency {latency:.1f} s per analysis")
    print(f"\nTotal spent on evals so far: ${total_spent():.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--variant", help="results folder name: baseline, v1, ...")
    parser.add_argument("--model", choices=sorted(PRICES), default="claude-haiku-5-5")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--tag", help="only cases with this tag, e.g. trap")
    parser.add_argument("--case", nargs="*", help="only these case ids")
    parser.add_argument("--budget", type=float, default=0.70, help="USD cap for all eval runs")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout-s", type=float, default=120)
    parser.add_argument("--summary", action="store_true", help="only print the summary")
    args = parser.parse_args()
    if args.summary:
        summarize()
    elif not args.variant:
        parser.error("--variant is required to run")
    else:
        run(args)


if __name__ == "__main__":
    main()

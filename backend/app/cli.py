"""Single-command CLI runner for all five Topic 16 assessment tasks.

Examples (run from backend/):
    python -m app.cli local-serving --goal "Explain local inference in one sentence."
    python -m app.cli json --goal "Summarize quantization." --constraint-mode gbnf
    python -m app.cli tool-shim --goal "Look up qwen2.5 quantization details."
    python -m app.cli benchmark
    python -m app.cli router --goal "Return a concise JSON answer about vLLM."
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import db, tasks


def format_benchmark_table(summary: dict[str, dict[str, Any]]) -> str:
    """Format per-provider benchmark summary statistics as a Markdown table."""
    lines = [
        "| Provider | Attempted | OK | Failed | Error Rate | Mean Latency (ms) | Mean Tok/s | In/Out Tokens | Pass Rate | Cost (USD) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ]
    for provider, stats in summary.items():
        tokens = (
            f"{stats.get('total_input_tokens')}/{stats.get('total_output_tokens')}"
            if stats.get("total_input_tokens") is not None or stats.get("total_output_tokens") is not None
            else "unavailable"
        )
        cost = (
            f"${stats['total_cost_usd']:.6f}"
            if stats.get("total_cost_usd") is not None
            else "unavailable"
        )
        lat = f"{stats['mean_latency_ms']:.2f}" if stats.get("mean_latency_ms") is not None else "—"
        tps = f"{stats['mean_tokens_per_second']:.2f}" if stats.get("mean_tokens_per_second") is not None else "—"
        err = f"{stats['error_rate'] * 100:.1f}%" if stats.get("error_rate") is not None else "—"
        pas = f"{stats['quality_pass_rate'] * 100:.1f}%" if stats.get("quality_pass_rate") is not None else "—"
        lines.append(
            f"| {provider} | {stats.get('attempted', 0)} | {stats.get('count', 0)} | {stats.get('failed_count', 0)} "
            f"| {err} | {lat} | {tps} | {tokens} | {pas} | {cost} |"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Topic 16 Open Source Models assessment tasks.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_local = sub.add_parser("local-serving", help="Task 1: call local OpenAI-compatible model")
    p_local.add_argument("--goal", required=True)

    p_json = sub.add_parser("json", help="Task 2: constrained JSON output")
    p_json.add_argument("--goal", required=True)
    p_json.add_argument("--constraint-mode", choices=["json_schema", "gbnf", "json_object"], default=None)

    p_tool = sub.add_parser("tool-shim", help="Task 3: prompt-based tool calling shim")
    p_tool.add_argument("--goal", required=True)

    sub.add_parser("benchmark", help="Task 4: 20-prompt benchmark with comparison table")

    p_router = sub.add_parser("router", help="Task 5: validated local-to-hosted fallback router")
    p_router.add_argument("--goal", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db.init_db()

    if args.command == "local-serving":
        out = tasks.local_serving(args.goal)
    elif args.command == "json":
        out = tasks.json_task(args.goal, constraint_mode=args.constraint_mode)
    elif args.command == "tool-shim":
        out = tasks.tools_task(args.goal)
    elif args.command == "benchmark":
        out = tasks.benchmark()
    elif args.command == "router":
        out = tasks.router_task(args.goal)
    else:  # pragma: no cover
        return 2

    print(json.dumps(out, indent=2, ensure_ascii=False))
    if args.command == "benchmark" and out.get("result", {}).get("summary"):
        print("\n" + format_benchmark_table(out["result"]["summary"]))
    return 0 if out.get("status") == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())

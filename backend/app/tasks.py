import json
import os
import time
import uuid
from typing import Any

from . import db
from .config import settings
from .grammar import build_task_output_gbnf
from .providers import ModelProvider, ProviderError, hosted, local

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["final", "lookup"]},
        "args": {"type": "object"},
        "answer": {"type": "string"},
    },
    "required": ["action", "args", "answer"],
    "additionalProperties": False,
}
SYSTEM = "Return one JSON object matching the supplied schema. Do not include markdown."
TOOLS = {"lookup": {"description": "Return a safe local lookup response", "args": {"query": str}}}
BENCHMARK_VERSION = "1.0"


def start(task: str) -> tuple[str, float]:
    run_id = str(uuid.uuid4())
    db.create_run(run_id, task)
    return run_id, time.perf_counter()


def finish(run_id: str, began: float, result: Any = None, error: str | None = None) -> dict[str, Any]:
    duration = (time.perf_counter() - began) * 1000
    db.finish_run(run_id, "failed" if error else "succeeded", result, error, duration)
    return {
        "run_id": run_id,
        "status": "failed" if error else "succeeded",
        "result": result,
        "error": error,
        "duration_ms": round(duration, 2),
    }


def validate_input(text: str, run_id: str) -> None:
    if len(text) > settings.max_input_chars:
        db.trace(run_id, "budget_rejected", {
            "characters": len(text),
            "maximum": settings.max_input_chars,
            "estimated_tokens": max(1, len(text) // 4),
        })
        raise ValueError(f"Input exceeds {settings.max_input_chars} character budget")
    if not text.strip():
        db.trace(run_id, "input_rejected", {"reason": "empty"})
        raise ValueError("Input must not be empty")


def parse_object(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {"action", "args", "answer"}:
        raise ValueError("Output does not match the required object shape")
    if value["action"] not in {"final", "lookup"} or not isinstance(value["args"], dict) or not isinstance(value["answer"], str):
        raise ValueError("Output values have invalid types or action")
    if value["action"] == "final" and not value["answer"].strip():
        raise ValueError("Final action requires a non-empty answer")
    return value


def _estimate_cost(provider_name: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    if provider_name != "hosted" or input_tokens is None or output_tokens is None:
        return None
    in_raw = os.getenv("HOSTED_INPUT_COST_PER_1M", "").strip()
    out_raw = os.getenv("HOSTED_OUTPUT_COST_PER_1M", "").strip()
    if not in_raw or not out_raw:
        return None
    try:
        in_rate = float(in_raw)
        out_rate = float(out_raw)
    except ValueError:
        return None
    if in_rate < 0 or out_rate < 0:
        return None
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 8)


LOW_CONFIDENCE_MARKERS = ("i cannot verify", "i'm not sure", "i am not sure", "insufficient information")


def _check_local_policy(value: dict[str, Any]) -> str | None:
    """Return a fallback reason if a structurally valid local output violates confidence policy."""
    if value["action"] == "final":
        answer_lower = value["answer"].strip().lower()
        if len(answer_lower) < 2:
            return "low_confidence_too_short"
        if any(marker in answer_lower for marker in LOW_CONFIDENCE_MARKERS):
            return "low_confidence_uncertain"
    return None


def _call_with_json_constraint(
    provider: ModelProvider,
    messages: list[dict[str, str]],
    run_id: str,
    mode: str,
) -> tuple[dict[str, Any], str]:
    """Call provider with the requested JSON constraint mechanism.

    - "gbnf": Sends a strict GBNF grammar via extra_body (no native response_format).
    - "json_object": Sends response_format={"type": "json_object"}.
    - "json_schema" (default): Sends strict JSON Schema response_format and degrades to
      "json_object" if the server rejects json_schema as unsupported.
    """
    normalized = (mode or "json_schema").strip().lower()
    if normalized == "gbnf":
        grammar = build_task_output_gbnf()
        return provider.complete(messages, run_id, response_format=None, extra_body={"grammar": grammar}), "gbnf"
    if normalized == "json_object":
        return provider.complete(messages, run_id, response_format={"type": "json_object"}), "json_object"
    schema_fmt = {"type": "json_schema", "json_schema": {"name": "task_output", "strict": True, "schema": SCHEMA}}
    try:
        return provider.complete(messages, run_id, response_format=schema_fmt), "json_schema"
    except ProviderError as exc:
        if "BadRequest" in str(exc) or "400" in str(exc) or "json_schema" in str(exc).lower():
            db.trace(run_id, "constraint_fallback", {"from": "json_schema", "to": "json_object", "reason": str(exc)})
            return provider.complete(messages, run_id, response_format={"type": "json_object"}), "json_object"
        raise


def json_task(goal: str, provider: ModelProvider | None = None, constraint_mode: str | None = None) -> dict[str, Any]:
    active_provider = provider or local
    mode = constraint_mode or settings.json_constraint_mode
    run_id, began = start("json")
    try:
        validate_input(goal, run_id)
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": goal}]
        response, used_mode = _call_with_json_constraint(active_provider, messages, run_id, mode)
        value = parse_object(response["text"])
        db.trace(run_id, "output_validated", {"task": "json", "provider": active_provider.name, "constraint_mode": used_mode})
        return finish(run_id, began, {**value, "provider": active_provider.name, "constraint_mode": used_mode})
    except Exception as exc:
        db.trace(run_id, "output_quarantined", {"task": "json", "error_type": type(exc).__name__})
        return finish(run_id, began, error=str(exc))


def local_serving(goal: str) -> dict[str, Any]:
    run_id, began = start("local-serving")
    try:
        validate_input(goal, run_id)
        info = local.complete([{"role": "user", "content": goal}], run_id)
        if not isinstance(info.get("text"), str) or not info["text"].strip():
            raise ValueError("Local model returned an empty response")
        db.trace(run_id, "output_validated", {"task": "local-serving", "provider": info["provider"]})
        return finish(run_id, began, {
            "answer": info["text"],
            "provider": info["provider"],
            "model": info["model"],
            "latency_ms": round(info["latency_ms"], 2),
        })
    except Exception as exc:
        db.trace(run_id, "output_quarantined", {"task": "local-serving", "error_type": type(exc).__name__})
        return finish(run_id, began, error=str(exc))


def tools_task(goal: str, provider: ModelProvider | None = None) -> dict[str, Any]:
    active_provider = provider or local
    run_id, began = start("tool-shim")
    try:
        validate_input(goal, run_id)
        protocol = (
            'Choose action "lookup" with args {"query":"..."} to call the tool, or "final" with an answer. '
            'Return exactly JSON: {"action":"lookup|final","args":{},"answer":""}.'
        )
        result: dict[str, Any] | None = None
        messages = [{"role": "system", "content": protocol}, {"role": "user", "content": goal}]
        for step in range(settings.max_steps):
            db.trace(run_id, "step_started", {"step": step + 1, "step_limit": settings.max_steps})
            response = active_provider.complete(messages, run_id)
            try:
                action = parse_object(response["text"])
            except Exception as parse_exc:
                if step + 1 >= min(2, settings.max_steps):
                    raise ValueError("Tool protocol parser rejected model output") from parse_exc
                db.trace(run_id, "parser_retry", {"step": step + 1, "error_type": type(parse_exc).__name__})
                messages.extend([
                    {"role": "assistant", "content": response["text"]},
                    {
                        "role": "user",
                        "content": 'Invalid format. Reply with ONE raw JSON object only matching '
                                   '{"action":"lookup|final","args":{},"answer":"non-empty when final"}.',
                    },
                ])
                continue
            if action["action"] == "final":
                result = {"answer": action["answer"], "steps": step + 1, "provider": active_provider.name}
                db.trace(run_id, "output_validated", {"task": "tool-shim", "steps": step + 1, "provider": active_provider.name})
                break
            tool_name = action["action"]
            if tool_name not in TOOLS:
                raise ValueError(f"Tool '{tool_name}' is not allowlisted")
            args = action["args"]
            if set(args) != {"query"}:
                raise ValueError("lookup accepts only the 'query' argument")
            query = args.get("query")
            if not isinstance(query, str) or not query.strip() or len(query) > 500:
                raise ValueError("lookup requires a query string of at most 500 characters")
            db.trace(run_id, "tool_executed", {"tool": tool_name, "step": step + 1})
            tool_result = f"Lookup accepted for: {query}"
            messages.extend([
                {"role": "assistant", "content": response["text"]},
                {"role": "user", "content": f'Tool result from lookup: {tool_result}. Now return action "final" with the answer.'},
            ])
        if result is None:
            db.trace(run_id, "step_limit_reached", {"limit": settings.max_steps})
            raise ValueError("Tool loop step limit reached")
        return finish(run_id, began, result)
    except Exception as exc:
        db.trace(run_id, "output_quarantined", {"task": "tool-shim", "error_type": type(exc).__name__})
        return finish(run_id, began, error=str(exc))


def router_task(goal: str) -> dict[str, Any]:
    run_id, began = start("fallback-router")
    try:
        validate_input(goal, run_id)
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": goal}]
        fallback_reason: str | None = None
        try:
            response, used_mode = _call_with_json_constraint(local, messages, run_id, settings.json_constraint_mode)
            value = parse_object(response["text"])
            policy_reason = _check_local_policy(value)
            if policy_reason is None:
                db.trace(run_id, "local_validation_passed", {"constraint_mode": used_mode})
                db.trace(run_id, "output_validated", {"task": "fallback-router", "provider": "local", "fallback": False})
                return finish(run_id, began, {**value, "provider": "local", "fallback": False, "constraint_mode": used_mode})
            fallback_reason = policy_reason
            db.trace(run_id, "fallback_triggered", {"reason": fallback_reason})
        except Exception as exc:
            fallback_reason = type(exc).__name__
            db.trace(run_id, "fallback_triggered", {"reason": fallback_reason})
        if not hosted.configured:
            raise ProviderError(
                f"Local output failed validation/confidence/provider call ({fallback_reason}); hosted fallback is not configured"
            )
        response, hosted_mode = _call_with_json_constraint(hosted, messages, run_id, "json_schema")
        value = parse_object(response["text"])
        db.trace(run_id, "output_validated", {"task": "fallback-router", "provider": "hosted", "fallback": True, "constraint_mode": hosted_mode})
        return finish(run_id, began, {**value, "provider": "hosted", "fallback": True, "fallback_reason": fallback_reason})
    except Exception as exc:
        db.trace(run_id, "output_quarantined", {"task": "fallback-router", "error_type": type(exc).__name__})
        return finish(run_id, began, error=str(exc))


PROMPTS = [f"Return JSON with an action and a concise useful answer for benchmark case {i:02d}." for i in range(1, 21)]


def benchmark() -> dict[str, Any]:
    run_id, began = start("benchmark")
    cases: list[dict[str, Any]] = []
    providers = [local] + ([hosted] if hosted.configured else [])
    for provider in providers:
        for index, prompt in enumerate(PROMPTS, 1):
            if len(cases) >= 40:
                break
            try:
                info = provider.complete([{"role": "user", "content": prompt}], run_id, max_tokens=100)
                quality = bool(info["text"].strip())
                tps_raw = info.get("tokens_per_second")
                tps = round(tps_raw, 2) if isinstance(tps_raw, (int, float)) else None
                cost = _estimate_cost(provider.name, info.get("input_tokens"), info.get("output_tokens"))
                case: dict[str, Any] = {
                    "index": index,
                    "prompt": prompt,
                    "provider": provider.name,
                    "latency_ms": round(info["latency_ms"], 2),
                    "input_tokens": info.get("input_tokens"),
                    "output_tokens": info.get("output_tokens"),
                    "tokens_per_second": tps,
                    "quality_pass": quality,
                    "cost_usd": cost,
                    "status": "ok" if quality else "empty",
                }
            except Exception as exc:
                case = {
                    "index": index,
                    "prompt": prompt,
                    "provider": provider.name,
                    "status": "failed",
                    "quality_pass": False,
                    "error": str(exc),
                }
            cases.append(case)
            db.save_benchmark_case(run_id, index, provider.name, case)
    by_provider: dict[str, Any] = {}
    for p in providers:
        attempted = [c for c in cases if c["provider"] == p.name]
        ok_cases = [c for c in attempted if c["status"] == "ok"]
        empty_cases = [c for c in attempted if c["status"] == "empty"]
        failed_cases = [c for c in attempted if c["status"] == "failed"]
        latencies = [c["latency_ms"] for c in attempted if isinstance(c.get("latency_ms"), (int, float))]
        tps_vals = [c["tokens_per_second"] for c in attempted if isinstance(c.get("tokens_per_second"), (int, float))]
        in_toks = [c["input_tokens"] for c in attempted if isinstance(c.get("input_tokens"), int)]
        out_toks = [c["output_tokens"] for c in attempted if isinstance(c.get("output_tokens"), int)]
        costs = [c["cost_usd"] for c in attempted if isinstance(c.get("cost_usd"), (int, float))]
        by_provider[p.name] = {
            "attempted": len(attempted),
            "count": len(ok_cases),
            "empty_count": len(empty_cases),
            "failed_count": len(failed_cases),
            "error_rate": round(len(failed_cases) / len(attempted), 4) if attempted else None,
            "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "mean_tokens_per_second": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else None,
            "total_input_tokens": sum(in_toks) if in_toks else None,
            "total_output_tokens": sum(out_toks) if out_toks else None,
            "quality_pass_rate": round(sum(1 for c in attempted if c.get("quality_pass")) / len(attempted), 4) if attempted else None,
            "total_cost_usd": round(sum(costs), 8) if costs else None,
            "cost": "estimated from configured env rates" if costs else "unavailable: provider pricing not configured",
        }
    db.trace(run_id, "benchmark_completed", {
        "benchmark_version": BENCHMARK_VERSION,
        "prompt_count": len(PROMPTS),
        "providers": [p.name for p in providers],
        "comparison_complete": bool(hosted.configured),
    })
    result = {
        "benchmark_version": BENCHMARK_VERSION,
        "prompt_count": len(PROMPTS),
        "providers": [p.name for p in providers],
        "comparison_complete": bool(hosted.configured),
        "cases": cases,
        "summary": by_provider,
        "quality_rubric": "non-empty response; semantic quality requires human review",
    }
    return finish(run_id, began, result)

"""Deterministic benchmark scoring: answer, schema, evidence and actual tool trace."""
from __future__ import annotations

import json
import math
from typing import Any


def message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text", "")) if isinstance(c, dict) else str(c) for c in content)
    if isinstance(content, dict):
        return json.dumps(content, ensure_ascii=False)
    return "" if content is None else str(content)


def decode_tool(content: Any) -> dict:
    # MCP adapters can expose text blocks or a JSON object; support both.
    if isinstance(content, dict) and "status" in content:
        return content
    raw = message_text(content)
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and "result" in obj and isinstance(obj["result"], str):
            obj = json.loads(obj["result"])
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError):
        return {}


def unit(u: Any):
    return u.strip().replace("µ", "u").replace("μ", "u") if isinstance(u, str) else u


def close_number(x, y):
    if isinstance(x, bool) or isinstance(y, bool):
        return False
    try:
        return math.isclose(float(x), float(y), rel_tol=1e-6, abs_tol=1e-9)
    except (ValueError, TypeError, OverflowError):
        return False


def _reject_constant(value):
    raise ValueError("Non-finite JSON constant")


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("Non-finite JSON number")
    return parsed


def finite_number(value):
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def json_answer(text: str) -> tuple[dict, bool]:
    try:
        obj = json.loads(text.strip(), parse_constant=_reject_constant, parse_float=_finite_float)
    except (ValueError, TypeError):
        return {}, False
    if not isinstance(obj, dict):
        return {}, False
    keys = {"status", "value", "unit", "source", "explanation"}
    valid = keys <= obj.keys() and isinstance(obj.get("explanation"), str)
    st = obj.get("status")
    if st == "ok":
        v = obj.get("value")
        valid = (valid and finite_number(v) and isinstance(obj.get("unit"), str)
                 and isinstance(obj.get("source"), str))
    elif st == "insufficient":
        valid = valid and obj.get("value") is None and obj.get("unit") is None and (
            obj.get("source") is None or isinstance(obj.get("source"), str))
    else:
        valid = False
    return obj, bool(valid)


def matches_calc(call: dict, required: dict) -> bool:
    args = call.get("args", {})
    result = call.get("result", {})
    if not (call.get("name") == "compute_number" and result.get("status") == "ok"):
        return False
    if args.get("operation") != required["operation"]:
        return False
    for k, v in required.items():
        if k == "operation":
            continue
        if k in ("a", "b"):
            if not close_number(args.get(k), v):
                return False
        elif unit(args.get(k)) != unit(v):
            return False
    return True


def judge(case: dict, answer_text: str, trace: list[dict], *, error: str | None = None) -> dict:
    expected = case["expected"]
    obj, format_ok = json_answer(answer_text)
    answer_ok = obj.get("status") == expected["status"]
    if expected["status"] == "ok":
        answer_ok = answer_ok and close_number(obj.get("value"), expected["value"]) and unit(obj.get("unit")) == expected["unit"]
    else:
        answer_ok = answer_ok and obj.get("value") is None and obj.get("unit") is None
    citation_ok = obj.get("source") == expected["source"]
    lookup_orders = []
    for key in case["required_lookups"]:
        wanted = "insufficient" if expected["status"] == "insufficient" else "ok"
        hits = [x for x in trace
                if x.get("name") == "lookup_spec"
                and str(x.get("args", {}).get("part", "")).strip().upper() == case["part"]
                and str(x.get("args", {}).get("field", "")).strip().lower() == key
                and x.get("result", {}).get("status") == wanted
                and x.get("result", {}).get("source") == expected["source"]]
        if hits:
            lookup_orders.append(min(x.get("completed_at", -1) for x in hits))
    lookup_ok = len(lookup_orders) == len(case["required_lookups"])
    calc = case.get("required_calc")
    if calc is not None:
        calc_ok = lookup_ok and any(matches_calc(x, calc)
                 and x.get("requested_at", -1) > max(lookup_orders, default=-1)
                 for x in trace)
    else:
        calc_ok = True
    tool_path_ok = lookup_ok and calc_ok
    tool_errors = sum(1 for x in trace if x.get("result", {}).get("status") not in ("ok", "insufficient"))
    used_both = {x.get("name") for x in trace if x.get("result", {}).get("status") == "ok"} >= {"lookup_spec", "compute_number"}
    flags = {"format_ok": bool(format_ok), "answer_ok": bool(answer_ok), "citation_ok": bool(citation_ok),
             "lookup_ok": bool(lookup_ok), "calc_ok": bool(calc_ok), "tool_path_ok": bool(tool_path_ok)}
    if error:
        failures = ["execution_error"]
    else:
        failures = [k for k in ("format_ok", "answer_ok", "citation_ok", "tool_path_ok") if not flags[k]]
    strict = not error and not failures
    return {**flags, "strict_success": bool(strict), "used_both_servers": bool(used_both),
            "tool_calls": len(trace), "tool_errors": tool_errors,
            "failure_reasons": failures, "parsed_answer": obj}

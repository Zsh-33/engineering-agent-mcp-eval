"""Local deterministic OpenAI-compatible fixture. Tests plumbing, not LLM quality.

It sees the user's question and actual tool responses only; no access to gold
answers or catalog files. It is deliberately independent of baseline/optimized prompts.
"""
from __future__ import annotations

import contextlib
import json
import re
import time
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engineering.judge import message_text, decode_tool


def tool_call(name, args):
    return {"id": "call_" + uuid.uuid4().hex[:16], "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}


def scripted_next(messages):
    user = next((m for m in reversed(messages) if m.get("role") == "user"), {})
    q = message_text(user.get("content"))
    part = re.search(r"\b[A-Z]{2,}[0-9][A-Z0-9]*\b", q)
    if not part:
        return {"content": json.dumps({"status": "insufficient", "value": None, "unit": None,
                                       "source": None, "explanation": "无型号"}, ensure_ascii=False)}
    part = part.group(0)
    if "junction_temperature_max_c" in q:
        fields, operation = ["junction_temperature_max_c"], None
    elif "范围宽度" in q:
        fields, operation = ["vin_max_v", "vin_min_v"], "subtract"
    elif "Iout max" in q:
        fields, operation = ["iout_max_a"], "convert_current"
    elif "Iq typ" in q:
        fields, operation = ["iq_typ_ma"], "convert_current"
    elif "Vin min" in q:
        fields, operation = ["vin_min_v"], None
    elif "Vin max" in q:
        fields, operation = ["vin_max_v"], None
    else:
        return {"content": json.dumps({"status": "insufficient", "value": None, "unit": None,
                                       "source": None, "explanation": "fixture cannot parse question"})}
    outputs = [decode_tool(m.get("content")) for m in messages if m.get("role") == "tool"]
    by_field = {o["field"]: o for o in outputs if "field" in o}
    missing = [f for f in fields if f not in by_field]
    if missing:
        return {"content": None, "tool_calls": [tool_call("lookup_spec", {"part": part, "field": f}) for f in missing]}
    first = by_field[fields[0]]
    source = first.get("source")
    if any(by_field[f].get("status") != "ok" for f in fields):
        result = {"status": "insufficient", "value": None, "unit": None, "source": source,
                  "explanation": "当前资料库未收录所需字段"}
    elif operation:
        last_calc = next((o for o in reversed(outputs) if o.get("operation") == operation), None)
        desired_unit = "V" if operation == "subtract" else ("mA" if fields[0] == "iout_max_a" else "uA")
        if last_calc is None:
            args = {"operation": operation, "a": first["value"]}
            if operation == "subtract":
                args["b"] = by_field["vin_min_v"]["value"]
            else:
                args.update({"from_unit": first["unit"], "to_unit": desired_unit})
            return {"content": None, "tool_calls": [tool_call("compute_number", args)]}
        if last_calc.get("status") != "ok":
            result = {"status": "insufficient", "value": None, "unit": None, "source": source,
                      "explanation": "计算工具失败"}
        else:
            result = {"status": "ok", "value": last_calc["value"], "unit": desired_unit,
                      "source": source, "explanation": "从目录查询后调用计算器"}
    else:
        result = {"status": "ok", "value": first["value"], "unit": first["unit"],
                  "source": source, "explanation": "目录字段查询结果"}
    return {"content": json.dumps(result, ensure_ascii=False)}


class FixtureHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path.rstrip("/") != "/v1/chat/completions":
            self.send_error(404)
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            msg = scripted_next(body["messages"])
            value = {
                "id": "chatcmpl-fixture-" + uuid.uuid4().hex[:12],
                "object": "chat.completion", "created": int(time.time()), "model": "scripted-fixture-v1",
                "choices": [{"index": 0, "message": {"role": "assistant", **msg},
                             "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
            }
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.send_error(500, "fixture error")

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def local_fixture():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

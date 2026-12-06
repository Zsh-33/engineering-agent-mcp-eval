"""LangChain orchestration with two persistent, separate MCP stdio sessions."""
from __future__ import annotations

import asyncio
import os
import sys
import time
from contextlib import asynccontextmanager, AsyncExitStack
from pathlib import Path

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI

from engineering.judge import message_text, decode_tool
from engineering.prompts import PROMPTS

ROOT = Path(__file__).resolve().parents[1]


def create_model(*, api_key: str, base_url: str, model: str) -> ChatOpenAI:
    kwargs = {}
    if base_url.startswith("http://127.0.0.1:"):
        # Local fixture must not be routed through a machine-wide proxy.
        import httpx2
        kwargs = {"http_client": httpx2.Client(trust_env=False),
                  "http_async_client": httpx2.AsyncClient(trust_env=False)}
    return ChatOpenAI(model=model, api_key=api_key, base_url=base_url.rstrip("/"),
                      temperature=0, timeout=40, max_retries=1,
                      use_responses_api=False, **kwargs)


@asynccontextmanager
async def connect_tools():
    # Explicit python executable supports Windows conda environments as well.
    client = MultiServerMCPClient({
        "specs": {"transport": "stdio", "command": sys.executable,
                  "args": [str(ROOT / "servers" / "spec_server.py")],
                  "env": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}},
        "calculator": {"transport": "stdio", "command": sys.executable,
                       "args": [str(ROOT / "servers" / "calc_server.py")],
                       "env": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}},
    })
    async with AsyncExitStack() as stack:
        all_tools = []
        for name in ("specs", "calculator"):
            session = await stack.enter_async_context(client.session(name))
            tools = await load_mcp_tools(session, server_name=name)
            all_tools.extend(tools)
        names = {x.name for x in all_tools}
        if names != {"lookup_spec", "compute_number"}:
            raise RuntimeError(f"Unexpected MCP tool discovery: {names}")
        yield all_tools


def make_agents(model, tools, names=("baseline", "optimized")):
    return {n: create_agent(model=model, tools=tools, system_prompt=PROMPTS[n]) for n in names}


def trace_messages(messages):
    trace, pending = [], {}
    for index, m in enumerate(messages):
        if isinstance(m, AIMessage):
            for call in m.tool_calls or ():
                rec = {"name": call["name"], "args": call.get("args", {}), "call_id": call.get("id"),
                       "requested_at": index, "completed_at": -1, "result": {}}
                trace.append(rec)
                pending[call.get("id")] = rec
        elif isinstance(m, ToolMessage):
            rec = pending.get(m.tool_call_id)
            if rec:
                rec["completed_at"] = index
                rec["result"] = decode_tool(m.content)
                if not rec["result"]:
                    rec["result"] = {"status": "error", "reason": "Unparseable MCP output"}
    final = next((m for m in reversed(messages) if isinstance(m, AIMessage) and not m.tool_calls), None)
    return message_text(final.content) if final is not None else "", trace


async def run_question(agent, question: str, timeout: float = 100):
    start = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            agent.ainvoke({"messages": [{"role": "user", "content": question}]},
                          config={"recursion_limit": 20}), timeout=timeout)
        answer, trace = trace_messages(result["messages"])
        error = None
    except Exception as e:
        # Never log credential-bearing exception text or headers. Preserve class/status.
        answer, trace = "", []
        error = type(e).__name__
        if getattr(e, "status_code", None):
            error += f" (HTTP {e.status_code})"
    return {"answer": answer, "trace": trace, "latency_s": round(time.perf_counter()-start, 4), "error": error}

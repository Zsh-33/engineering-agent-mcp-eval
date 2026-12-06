"""Actually launch both MCP servers and verify two kinds of cross-service requests."""
import json
import os
import unittest

os.environ["LANGSMITH_TRACING"] = "false"
from engineering.agent import connect_tools, create_model, make_agents, run_question
from engineering.data_pipeline import build_cases, load_raw
from engineering.judge import judge
from engineering.mock_provider import local_fixture


class MCPIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_multiple_servers_with_langchain(self):
        cases = {r["id"]:r for r in build_cases(load_raw())}
        with local_fixture() as url:
            model = create_model(api_key="local-test-not-a-secret",base_url=url,model="scripted-fixture-v1")
            async with connect_tools() as tools:
                self.assertEqual({t.name for t in tools},{"lookup_spec","compute_number"})
                agents=make_agents(model,tools)
                # Ensure both prompt branches use the same real agent/runtime.
                for variant, case_id in [("baseline","TPS7A02-IQ_UA"),("optimized","TPS7A02-VIN_SPAN"),
                                         ("optimized","TPS7A02-MISSING")]:
                    c=cases[case_id]
                    r=await run_question(agents[variant],c["question"],timeout=25)
                    self.assertIsNone(r["error"])
                    score=judge(c,r["answer"],r["trace"])
                    self.assertTrue(score["strict_success"],score)
                    if c["kind"]!="refusal":
                        self.assertTrue(score["used_both_servers"])

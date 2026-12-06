# EngineeringAgent | LangChain 多 MCP 工程规格问答与 Prompt 评测

基于公开半导体器件目录构建一个可复现的小型 Agent benchmark，覆盖 **数据清洗 → 模型调用 → 多 MCP 协同 → 自动评测 → Prompt A/B**。这是个人学习作品集项目；不使用企业内部数据和真实客户资料。

**Status:** source-grounded dataset, LangChain agent, two MCP servers, scoring pipeline, 9 automated tests and local integration replay implemented. Live model results must be produced using your own authorized model endpoint.

> **Verified (local deterministic API fixture, not a live LLM):** 48/48 test flows pass, 24 questions use both independent MCP servers, 80 real MCP tool calls, 0 tool errors. These figures validate the engineering integration and scorer; they are not LLM accuracy or evidence that the optimized prompt improves a real model.

[离线轨迹演示（下载后用浏览器打开）](demo.html) · [联调报告](results/integration_smoke/REPORT.md) · [逐题轨迹](results/integration_smoke/traces.jsonl) · [项目解读](docs/LEARNING_GUIDE.md) · [数据来源](data/README.md)

## 1. Architecture

```mermaid
flowchart TD
    Q[Question only] --> A[LangChain Agent]
    A <--> M[ChatOpenAI / model endpoint]
    A <--> C1[MCP client: specs]
    A <--> C2[MCP client: calculator]
    C1 <--> S1[Independent stdio lookup server]
    C2 <--> S2[Independent stdio calculator server]
    S1 --> D[Curated TI catalog JSON]
    S2 --> X[Bounded Decimal operations]
    A --> J[Deterministic answer + trace judge]
    G[Reference answers - judge only] --> J
    J --> R[JSONL / CSV / summary / report]
```

- **Catalog MCP**: exact part + field lookup, returns structured value/unit/source/status, with explicit insufficient information.
- **Calculator MCP**: validate parameters; safe unit conversion or arithmetic without `eval`.
- **Agent**: LangChain `create_agent`, `ChatOpenAI` and `MultiServerMCPClient` with two separate persistent stdio sessions. The model decides which tools to call, using returned values for downstream calculations.
- **Benchmark**: 8 documented device models, 32 numeric catalog entries, 48 templated cases. Device-level split: 12 development / 36 held-out cases.
- **Evaluation**: strict JSON, numeric correctness (tolerance), unit, source, actual tool trace and argument order; reports paired A/B statistics only for live-model runs.

## 2. Quick start (Windows, D drive)

Use Python 3.11 or 3.12. In PowerShell, activate the environment from the prior setup and navigate to the extracted/cloned project directory:

```powershell
conda activate D:\AI\envs\engineering-agent
cd D:\AI\EngineeringAgent
$env:PIP_CACHE_DIR = "D:\AI\cache\pip"
python -m pip install -r requirements.txt -i https://pypi.org/simple
python -m engineering.data_pipeline
python -m unittest discover -s tests -v
python run.py smoke --split all
```

Use directory paths appropriate to your installation. The smoke test initiates a loopback-only HTTP fixture and actual LangChain/MCP calls; no API key, GPU or paid provider is required. Run the commands from the directory containing `run.py`. The default output folder for your new smoke run is `results/local_smoke/<timestamp>/`.

## 3. Live model evaluation (finish the empirical experiment)

Default is a DashScope Beijing compatible endpoint and `qwen-plus`. Check model availability and match the endpoint to your own API key. [Provider connection guide](https://help.aliyun.com/zh/model-studio/base-url).

```powershell
# A tiny development trial first; the program asks for an API key with hidden input.
python run.py eval --split dev --limit 2 --prompt both
# Inspect the trial outputs. Once ready, evaluate the held-out set (72 agent trajectories).
python run.py eval --split test --prompt both
```

The live step may incur API charges and each trajectory can make multiple model requests. The code never embeds or logs API credentials. You can provide `DASHSCOPE_API_KEY` locally, or `LLM_API_KEY` for a custom HTTPS provider. Never paste keys into code, chat, GitHub or screenshots.

Optional alternate model/endpoint:

```powershell
$env:LLM_MODEL = "qwen-plus"
$env:LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
python run.py eval --split test --prompt both
```

A run writes `results/live/<timestamp>/traces.jsonl`, `scores.csv`, `summary.json`, and `REPORT.md`. Local live runs are ignored by git until manually reviewed. Authentication errors or three consecutive execution errors stop the run; incomplete runs are flagged. Use different endpoints/model names only with matching keys.

**Do not interpret the prepackaged mock report as a real model experiment.** The fixture is deterministic, ignores the difference between prompts, and receives only the question and actual tool output. It checks the end-to-end path, not intelligence. Live A/B comparison is intentionally not prefilled.

For a single user-defined question, including variants not in the benchmark:

```powershell
python run.py ask "TPS7A02 的典型静态电流换算成 uA 是多少？"
```

This command prints the live model answer and actual tool trace; scoring is only available for questions with defined gold answers.

## 4. A/B evaluation design

| Condition | Prompt strategy |
|---|---|
| A: baseline | Shared JSON output contract and general use-tools instruction |
| B: structured | Same contract plus explicit lookup-first, unit verification, cross-tool dependency, and insufficient-data rules |

Use the same fixed model, temperature, tools, cases, and scoring; randomize each question's A/B order with seed 42. Development cases are separate by device; do not tune on the held-out set. Strict success requires answer, format, provenance and the actual successful lookup(s) + calculator call where needed; a guessed correct number without the required trace fails. Analyze failure categories and paired discordant cases; the exploratory McNemar calculation assumes independent pairs, which may not hold for templates sharing devices.

## 5. Repository map

```text
data/                     raw catalog, normalized corpus, dev/test gold
servers/                  two real MCP stdio servers
engineering/              pipeline, agent, prompts, parser/scorer, local fixture, report
tests/                    normalization, units, fail-closed and end-to-end tests
run.py                    smoke + live evaluation CLI
results/integration_smoke actual local fixture verification
docs/                     implementation explanation and learning checklist
tools/                    replay generation
```

## 6. Limitations

- Small structured catalog; no generalized document parsing, vector RAG, CAD, circuit simulation, or industrial deployment is claimed.
- The reference answers are templated; corpus absence is not absence from the manufacturer's complete datasheets.
- Prompt B was designed as a testable engineering hypothesis. Actual improvement or degradation is determined by the live held-out evaluation.
- API behavior may vary with model versions and provider; exact versions and local output paths should be recorded when reproducing.

Public specification facts are credited to the manufacturer's product pages listed in [data/README.md](data/README.md). The project uses LangChain, MCP Python SDK and the OpenAI-compatible API interface; no third-party package source or proprietary data is bundled.

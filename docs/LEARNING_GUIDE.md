# 项目理解与复现指南

这份项目不是大模型参数微调；它是围绕知满科技 JD 的 Agent 工程与数据评测练习。真正需要掌握的是代码怎样工作、判断规则是否可信，以及怎么通过实验判断 Prompt 对任务完成效果的影响。

## 一、从输入到输出（先跟一条完整轨迹）

1. `run.py` 读取某一道 JSONL 中的问题（模型不接触 reference）。
2. `engineering/agent.py:connect_tools` 启动两个独立 Python 进程，通过 MCP 的 stdio 通信完成工具发现。LangChain MCP adapter 转换为 LangChain Tool。
3. `create_agent` 接收模型、工具和指定系统提示词。模型输出结构化 tool call；Agent 调用 MCP Tool，把 ToolMessage 返回给模型；直到生成最终回答。
4. `lookup_spec` 根据精确型号和字段读取目录。比如 TPS7A02 的 Iq 使用目录 mA 值。
5. `compute_number` 进行从 mA 到 uA 的单位换算。它按声明的操作符处理 Decimal，避免执行任意字符串。
6. `trace_messages` 从实际 LangChain 消息中收集工具名、参数、调用顺序及工具响应。
7. `judge` 将最终 JSON 和真实轨迹与参考答案比较。没有正确查证路径的巧合答案无法严格通过。
8. `report` 生成逐题日志、指标、失败分类，以及真实模型 A/B 的配对结果。

## 二、按文件学习

| 建议时间 | 文件 | 需要理解 |
|---|---|---|
| 20 分钟 | data/catalog_raw.csv、engineering/data_pipeline.py | 字段规范、单位、拆分依据、为何 gold 单独生成 |
| 25 分钟 | servers/、engineering/specs.py、engineering/calculator.py | MCP Server 是什么；为何必须先查询后计算；如何拒答 |
| 30 分钟 | engineering/agent.py | ChatOpenAI、客户端、ToolMessage、Agent 循环、调用异常 |
| 30 分钟 | engineering/prompts.py、engineering/judge.py | A/B 公平控制；多指标；如何判断真正协同 |
| 20 分钟 | results/integration_smoke/、engineering/report.py | 如何解释 48/48；为什么不是 LLM 正确率；配对比较和局限 |
| 30 分钟起 | 在本地用真实模型 API 运行 dev、test | 选取真实失败轨迹，改变 Prompt，再用固定测试集比较 |

## 三、面试自检

- LangChain 与 Hugging Face、PyTorch 分别属于哪一层？这里为何没有训练模型权重？
- 普通 function calling 与 MCP 的关系？Host / Client / Server 怎么分工？
- 为什么两个 Python MCP 服务器而不是把函数直接塞进一个文件？协议带来的工程价值是什么？
- 如何从实际消息证明查到了正确的数据、计算器接收的是检索结果而不是猜测？
- 为什么要有未收录字段题？如何避免把缺失说成事实？
- 为什么对照同一个测试集？McNemar 检验用哪些配对？本项目有何独立性限制？
- 为什么 mock 48/48 不是模型评测？真正 A/B 的 API 结果是什么？
- 如果真实 API 失败，如何用错误类型、工具轨迹、输出 JSON 等定位问题？

## 四、可诚实描述的当前成果与待验证内容

已完成：公开目录结构化、48 道题与分组、两套真实 MCP Server、LangChain Tool 调用、Prompt A/B 脚本、评分器、联调报告和逐题记录。已验证的是本地 scripted fixture，不是实际大模型能力。

待你运行并查看真实实验：实际模型与接口、真实模型的答案和工具路径通过率、A/B 差值、错误模式，必要时调整开发集 Prompt。写进简历前，应以真实报告和个人理解为依据，不能虚构优化收益。

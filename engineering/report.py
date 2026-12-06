"""Generate machine-readable, tabular and human-readable evaluation outputs."""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


def proportion(rows, key):
    return round(sum(bool(r.get("scores", {}).get(key)) for r in rows) / len(rows), 6) if rows else None


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k/n
    den = 1 + z*z/n
    ctr = (p + z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den
    return [round(max(0, ctr-half), 6), round(min(1, ctr+half), 6)]


def paired(rows, expected_cases):
    group = defaultdict(dict)
    for r in rows:
        if not r.get("error"):
            group[r["case_id"]][r["prompt"]] = r["scores"]["strict_success"]
    matched = [v for v in group.values() if {"baseline", "optimized"} <= v.keys()]
    both = sum(v["baseline"] and v["optimized"] for v in matched)
    a = sum(v["baseline"] and not v["optimized"] for v in matched)
    b = sum(not v["baseline"] and v["optimized"] for v in matched)
    neither = len(matched)-both-a-b
    n = a+b
    # Exact McNemar under independent pairs; report only as exploratory.
    p = min(1.0, 2*sum(math.comb(n, i) for i in range(min(a,b)+1))/2**n) if n else 1.0
    return {"valid_pairs": len(matched), "planned_cases": expected_cases, "both_pass": both,
            "baseline_only": a, "optimized_only": b, "neither": neither,
            "strict_success_difference": round((b-a)/len(matched),6) if matched else None,
            "mcnemar_exact_p_exploratory": round(p, 8) if matched else None,
            "note": "Questions share devices/templates; paired p-value is exploratory. API failures are excluded from pairing."}


def summarize(rows, metadata):
    groups = defaultdict(list)
    for r in rows:
        groups[r["prompt"]].append(r)
    by_prompt = {}
    for label, rs in sorted(groups.items()):
        ok = sum(r["scores"]["strict_success"] for r in rs)
        by_kind = {}
        for k in sorted({r["kind"] for r in rs}):
            ks = [r for r in rs if r["kind"] == k]
            by_kind[k] = {"n": len(ks), "strict_success_rate": proportion(ks, "strict_success"),
                          "tool_path_rate": proportion(ks, "tool_path_ok")}
        failures = Counter(reason for r in rs for reason in r["scores"]["failure_reasons"])
        by_prompt[label] = {
            "attempted": len(rs), "execution_errors": sum(bool(r.get("error")) for r in rs),
            "strict_success_count": ok,
            "strict_success_rate": proportion(rs, "strict_success"),
            "strict_success_wilson_95_exploratory": wilson(ok, len(rs)) if metadata["mode"] == "live_llm" else None,
            "answer_rate": proportion(rs, "answer_ok"),
            "format_rate": proportion(rs, "format_ok"),
            "citation_rate": proportion(rs, "citation_ok"),
            "tool_path_rate": proportion(rs, "tool_path_ok"),
            "dual_server_cases": sum(r["scores"]["used_both_servers"] for r in rs),
            "tool_calls": sum(r["scores"]["tool_calls"] for r in rs),
            "tool_errors": sum(r["scores"]["tool_errors"] for r in rs),
            "mean_latency_seconds": round(sum(r["latency_s"] for r in rs)/len(rs),4),
            "failure_counts": dict(failures), "by_kind": by_kind,
        }
    summary = {**metadata, "attempted_runs": len(rows), "complete": len(rows)==metadata["planned_runs"],
               "no_execution_errors": not any(r.get("error") for r in rows), "by_prompt": by_prompt}
    if metadata["mode"] == "live_llm" and set(groups) == {"baseline","optimized"}:
        summary["paired_comparison"] = paired(rows, metadata["planned_cases"])
    return summary


def write_outputs(out: Path, rows: list[dict], metadata: dict):
    out.mkdir(parents=True, exist_ok=True)
    summary = summarize(rows, metadata)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    fields = ["case_id", "split", "part", "kind", "prompt", "error", "latency_s",
              "strict_success", "format_ok", "answer_ok", "citation_ok", "tool_path_ok",
              "used_both_servers", "tool_calls", "tool_errors", "failure_reasons"]
    with (out/"scores.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            a = {**r, **r["scores"]}
            a["failure_reasons"] = ";".join(a["failure_reasons"])
            w.writerow(a)
    def pct(x):
        return "—" if x is None else f"{x*100:.1f}%"
    mode = "本地确定性 API fixture（非真实大模型）" if metadata["mode"] == "mock_integration" else "真实模型 API"
    lines = ["# EngineeringAgent 评测结果", "", f"- 运行模式：**{mode}**",
             f"- 模型：`{metadata['model']}`；划分：{metadata['split']}",
             f"- 已运行 {len(rows)}/{metadata['planned_runs']} 条，是否完成：{summary['complete']}；执行错误：{not summary['no_execution_errors']}",
             "", "| Prompt | 样本 | 严格通过 | 答案 | 来源 | 工具路径 | 双服务调用 | 平均秒/题 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, s in summary["by_prompt"].items():
        lines.append(f"| {name} | {s['attempted']} | {pct(s['strict_success_rate'])} | {pct(s['answer_rate'])} | "
                     f"{pct(s['citation_rate'])} | {pct(s['tool_path_rate'])} | {s['dual_server_cases']} | {s['mean_latency_seconds']:.3f} |")
    lines += ["", "严格通过 = JSON 格式、答案/单位、来源链接、真实工具路径均正确。", ""]
    for name, s in summary["by_prompt"].items():
        lines += [f"## {name} 分题型", "", "| 类别 | n | 严格通过率 |工具路径通过率|", "|---|---:|---:|---:|"]
        for kind, t in s["by_kind"].items():
            lines.append(f"| {kind} | {t['n']} | {pct(t['strict_success_rate'])} | {pct(t['tool_path_rate'])} |")
        lines += ["", f"失败原因: {json.dumps(s['failure_counts'], ensure_ascii=False)}", ""]
    if "paired_comparison" in summary:
        p = summary["paired_comparison"]
        lines += ["## 配对 Prompt A/B（仅成功执行的配对）", "",
                  f"有效配对 {p['valid_pairs']}/{p['planned_cases']}；A独对 {p['baseline_only']}；B独对 {p['optimized_only']}；"
                  f"同时通过 {p['both_pass']}；同时失败 {p['neither']}。",
                  f"严格通过率差 B−A = {pct(p['strict_success_difference'])}；探索性 McNemar p={p['mcnemar_exact_p_exploratory']}。",
                  "", p["note"], ""]
    if metadata["mode"] == "mock_integration":
        lines += ["## 解释边界", "", "**这些指标验证系统、数据、真实 MCP 调用和评分逻辑; 不代表大模型质量或 Prompt 优化收益。**",
                  "本地 fixture 按问题类型和真实工具输出确定性路由，不接受参考答案；没有连外部模型。", ""]
    else:
        lines += ["## 解释边界", "", "测试题由固定目录字段及单位换算规则生成；同器件内部题目可能相关。"
                  "结果描述此小型 benchmark 与指定模型，不能推广到工业生产或证明因果改善。", ""]
    lines += ["逐题明细见 scores.csv；模型回复与工具轨迹见 traces.jsonl。"]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return summary

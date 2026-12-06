"""Build an interactive offline replay using actual logged fixture traces."""
from __future__ import annotations
import argparse, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("--traces",type=Path,default=ROOT/"results/integration_smoke/traces.jsonl")
p.add_argument("--summary",type=Path,default=ROOT/"results/integration_smoke/summary.json")
p.add_argument("--output",type=Path,default=ROOT/"demo.html")
a=p.parse_args()
rows=[json.loads(x) for x in a.traces.read_text(encoding="utf-8").splitlines() if x.strip()]
meta=json.loads(a.summary.read_text(encoding="utf-8"))
payload=json.dumps({"rows":rows,"summary":meta},ensure_ascii=False).replace("</","<\\/")
template=r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>EngineeringAgent · 真实工具轨迹回放</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f8fb;color:#17233b;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1060px;margin:auto;padding:28px 18px 45px}header{border-bottom:1px solid #dbe2ec;margin-bottom:18px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:12px 0 6px}p{margin:5px 0 12px}small{color:#52647b}.note{background:#fff7e0;border-left:4px solid #c18b2a;padding:10px 12px;border-radius:6px}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:18px 0}.metric,.panel{background:white;border:1px solid #dce3ee;border-radius:10px;padding:14px}.metric b{display:block;font-size:24px;color:#184d7b}.panel{margin:12px 0}.picker{display:flex;gap:8px;align-items:center;flex-wrap:wrap}select{max-width:100%;font:inherit;padding:8px;border:1px solid #b8c6d8;background:#fff;border-radius:6px}button{font:inherit;padding:7px 12px;border-radius:6px;border:1px solid #c2ccda;background:#fff;color:#184d7b;cursor:pointer}.flow{display:flex;flex-wrap:wrap;gap:10px;align-items:stretch}.step{background:#f3f7fd;border:1px solid #c8d7ea;border-radius:8px;flex:1;min-width:225px;padding:10px}.step strong{display:block}.step pre,pre{margin:6px 0;font:12px/1.5 monospace;white-space:pre-wrap;overflow-wrap:anywhere}.pass{color:#137b4c;font-weight:700}.fail{color:#ba382b;font-weight:700}code{font-size:13px}.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:720px){.metrics{grid-template-columns:repeat(2,1fr)}.two{grid-template-columns:1fr}.step{min-width:100%}}
</style></head><body><main>
<header><small>LANGCHAIN · MODEL CONTEXT PROTOCOL · BENCHMARK</small><h1>EngineeringAgent · 工程规格问答</h1><p>从运行日志回放检索、计算、回答和评分。</p></header>
<div id="notice" class="note"></div>
<div class="metrics" id="metrics"></div>
<section class="panel"><h2>选择一道实际运行题目</h2><div class="picker"><select id="choice" aria-label="选择题目"></select><button id="previous">上一题</button><button id="next">下一题</button><button id="example">查看双 MCP 示例</button></div>
<p id="question"></p><div id="status"></div></section>
<section class="panel"><h2>真实 MCP 调用轨迹</h2><div id="flow" class="flow"></div></section>
<div class="two"><section class="panel"><h2>最终回答</h2><pre id="answer"></pre></section><section class="panel"><h2>参考答案与评分</h2><pre id="gold"></pre><pre id="scores"></pre></section></div>
<small>数据来源：TI 产品目录页面。当前语料为精选目录字段，不可作为真实硬件安全、设计或选型保证。</small>
</main>
<script>
const DATA=__DATA__;
const rows=DATA.rows, meta=DATA.summary, sel=document.getElementById('choice');
const get=id=>document.getElementById(id), pretty=x=>JSON.stringify(x,null,2);
get('notice').textContent=meta.mode==='mock_integration'?'本页是本地确定性 API fixture 的联调结果。MCP 调用是真实的；不代表真实大模型正确率或 Prompt 优化提升。':'本页来自真实模型 API 的逐题运行日志。';
const selected=rows.filter(r=>r.scores.strict_success).length, dual=rows.filter(r=>r.scores.used_both_servers).length, calls=rows.reduce((n,r)=>n+r.scores.tool_calls,0);
[['运行题数',rows.length],['严格通过',selected+'/'+rows.length],['双 MCP 协同',dual],['工具调用次数',calls]].forEach(([label,value])=>{const div=document.createElement('div');div.className='metric';const b=document.createElement('b');b.textContent=value;div.append(b,document.createTextNode(label));get('metrics').append(div)});
rows.forEach((r,i)=>{let op=document.createElement('option');op.value=i;op.textContent=r.case_id+' · '+r.kind+' · '+r.prompt;sel.append(op)});
function show(i){i=Math.max(0,Math.min(rows.length-1,i));sel.value=i;const r=rows[i];get('question').textContent=r.question;get('status').textContent=r.scores.strict_success?'严格通过':'未通过：'+r.scores.failure_reasons.join(', ');get('status').className=r.scores.strict_success?'pass':'fail';get('answer').textContent=r.answer;get('gold').textContent=pretty(r.expected);get('scores').textContent=pretty(Object.fromEntries(Object.entries(r.scores).filter(([k])=>k!=='parsed_answer')));get('flow').replaceChildren();r.trace.forEach((t,j)=>{let step=document.createElement('div');step.className='step';let title=document.createElement('strong');title.textContent=(j+1)+'. '+(t.name==='lookup_spec'?'目录 MCP / lookup_spec':'计算 MCP / compute_number');let args=document.createElement('pre');args.textContent='输入\n'+pretty(t.args);let result=document.createElement('pre');result.textContent='返回\n'+pretty(t.result);step.append(title,args,result);get('flow').append(step)})}
sel.addEventListener('change',()=>show(Number(sel.value)));get('previous').addEventListener('click',()=>show(Number(sel.value)-1));get('next').addEventListener('click',()=>show(Number(sel.value)+1));get('example').addEventListener('click',()=>show(Math.max(0,rows.findIndex(r=>r.kind==='range'))));show(Math.max(0,rows.findIndex(r=>r.kind==='range')));
</script></body></html>'''
# Fix visible newline escapes in pre labels (JS source should contain one backslash).
template=template.replace("\\\\n","\\n")
a.output.write_text(template.replace("__DATA__",payload),encoding="utf-8")
print(f"Replay created: {a.output} ({len(rows)} actual trace rows)")

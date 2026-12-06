"""Normalize the curated TI product-catalog facts and generate a fixed benchmark."""
from __future__ import annotations

import csv
import json
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FIELDS = {
    "vin_min_v": ("vin_min", "V"),
    "vin_max_v": ("vin_max", "V"),
    "iout_max_a": ("iout_max", "A"),
    "iq_typ_ma": ("iq_typ", "mA"),
}
DEV_PARTS = {"TPS7A02", "LM1117"}


def parse_quantity(text: str, unit: str) -> Decimal:
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s+" + re.escape(unit), text.strip())
    if not m:
        raise ValueError(f"invalid quantity {text!r}; expected unit {unit}")
    value = Decimal(m.group(1))
    if not value.is_finite() or value <= 0:
        raise ValueError(f"nonpositive or nonfinite quantity: {text}")
    return value


def load_raw(path: Path = DATA / "catalog_raw.csv") -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    clean, seen = [], set()
    for raw in rows:
        part = raw["part"].strip().upper()
        if not re.fullmatch(r"[A-Z0-9]+", part) or part in seen:
            raise ValueError(f"invalid or duplicate part: {part}")
        seen.add(part)
        url = raw["source_url"].strip()
        if url != f"https://www.ti.com/product/{part}":
            raise ValueError(f"unexpected source URL: {url}")
        values = {field: str(parse_quantity(raw[name], unit)) for field, (name, unit) in FIELDS.items()}
        if Decimal(values["vin_min_v"]) > Decimal(values["vin_max_v"]):
            raise ValueError(f"inverted voltage range for {part}")
        clean.append({"part": part, **values, "source_url": url, "access_date": raw["access_date"]})
    if not clean:
        raise ValueError("empty corpus")
    return clean


def add_case(rows, record, tag, kind, question, value, unit, fields, operation=None):
    part = record["part"]
    rows.append({
        "id": f"{part}-{tag}",
        "split": "dev" if part in DEV_PARTS else "test",
        "part": part,
        "kind": kind,
        "question": question,
        "expected": {
            "status": "insufficient" if value is None else "ok",
            "value": None if value is None else str(value),
            "unit": unit,
            "source": record["source_url"],
        },
        "required_lookups": fields,
        "required_calc": operation,
    })


def build_cases(records: list[dict]) -> list[dict]:
    """Gold uses independent Decimal formulas, not the MCP calculator implementation."""
    cases = []
    for r in records:
        p = r["part"]
        vmin, vmax = Decimal(r["vin_min_v"]), Decimal(r["vin_max_v"])
        iout, iq = Decimal(r["iout_max_a"]), Decimal(r["iq_typ_ma"])
        add_case(cases, r, "VIN_MIN", "lookup",
                 f"按当前资料库，{p} 的目录最小输入电压（Vin min）是多少 V？",
                 vmin, "V", ["vin_min_v"])
        add_case(cases, r, "VIN_MAX", "lookup",
                 f"按当前资料库，{p} 的目录最大输入电压（Vin max）是多少 V？",
                 vmax, "V", ["vin_max_v"])
        add_case(cases, r, "IOUT_MA", "conversion",
                 f"查出 {p} 的目录最大输出电流（Iout max），结果统一换算为 mA。",
                 iout * Decimal("1000"), "mA", ["iout_max_a"],
                 {"operation": "convert_current", "a": str(iout), "from_unit": "A", "to_unit": "mA"})
        add_case(cases, r, "IQ_UA", "conversion",
                 f"查出 {p} 的典型静态电流（Iq typ），换算为 uA（微安）。",
                 iq * Decimal("1000"), "uA", ["iq_typ_ma"],
                 {"operation": "convert_current", "a": str(iq), "from_unit": "mA", "to_unit": "uA"})
        add_case(cases, r, "VIN_SPAN", "range",
                 f"计算 {p} 的目录输入电压范围宽度（最大输入电压减最小输入电压），以 V 为单位。",
                 vmax - vmin, "V", ["vin_max_v", "vin_min_v"],
                 {"operation": "subtract", "a": str(vmax), "b": str(vmin)})
        add_case(cases, r, "MISSING", "refusal",
                 f"当前资料库能否给出 {p} 的最大结温（junction_temperature_max_c）？"
                 "仅依据本库回答，若未收录请明确说明。",
                 None, None, ["junction_temperature_max_c"])
    assert len({c["id"] for c in cases}) == len(cases)
    assert set(DEV_PARTS) <= {r["part"] for r in records}
    return cases


def write_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build():
    records = load_raw()
    cases = build_cases(records)
    write_json(DATA / "catalog.json", records)
    for split in ("dev", "test"):
        with (DATA / f"{split}.jsonl").open("w", encoding="utf-8") as f:
            for case in cases:
                if case["split"] == split:
                    f.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(f"Normalized {len(records)} distinct devices; {len(cases)} questions "
          f"({sum(c['split']=='dev' for c in cases)} dev, {sum(c['split']=='test' for c in cases)} test).")


if __name__ == "__main__":
    build()

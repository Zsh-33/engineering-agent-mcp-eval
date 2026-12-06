"""Pure lookup logic: a bounded, auditable structured knowledge source."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    "vin_min_v": ("V", "目录最小输入电压"),
    "vin_max_v": ("V", "目录最大输入电压"),
    "iout_max_a": ("A", "目录最大输出电流"),
    "iq_typ_ma": ("mA", "典型静态电流"),
}


def lookup(part: str, field: str, catalog_path: Path = ROOT / "data" / "catalog.json") -> dict:
    part = part.strip().upper()
    field = field.strip().lower()
    # Read only the curated catalog; no arbitrary file paths or network access.
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    record = next((x for x in catalog if x["part"] == part), None)
    if record is None:
        return {"status": "not_found", "part": part, "field": field, "value": None,
                "unit": None, "source": None, "reason": "本库未收录该型号"}
    source = record["source_url"]
    if field not in FIELDS:
        return {"status": "insufficient", "part": part, "field": field, "value": None,
                "unit": None, "source": source, "reason": "本库未收录该字段"}
    unit, label = FIELDS[field]
    return {"status": "ok", "part": part, "field": field, "value": float(record[field]),
            "unit": unit, "source": source, "label": label}

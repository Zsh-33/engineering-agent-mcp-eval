"""Deliberately constrained calculations; never use eval or execute input."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Literal

Operation = Literal["subtract", "multiply", "convert_current"]
FACTORS = {"A": Decimal("1"), "mA": Decimal("0.001"), "uA": Decimal("0.000001")}


def normalize_current_unit(unit: str) -> str:
    return unit.strip().replace("µ", "u").replace("μ", "u")


def calculate(operation: Operation, a: float, b: float | None = None,
              from_unit: str = "", to_unit: str = "") -> dict:
    try:
        x = Decimal(str(a))
        if not x.is_finite() or abs(x) > Decimal("1e12"):
            raise ValueError("a must be finite and within ±1e12")
        if operation == "convert_current":
            source, target = normalize_current_unit(from_unit), normalize_current_unit(to_unit)
            if source not in FACTORS or target not in FACTORS:
                raise ValueError("current units must be A, mA or uA")
            result = x * FACTORS[source] / FACTORS[target]
            return {"status": "ok", "operation": operation, "value": float(result), "unit": target}
        if b is None:
            raise ValueError("b required")
        y = Decimal(str(b))
        if not y.is_finite() or abs(y) > Decimal("1e12"):
            raise ValueError("b must be finite and within ±1e12")
        if operation == "subtract":
            result = x - y
        elif operation == "multiply":
            result = x * y
        else:
            raise ValueError("unsupported operation")
        return {"status": "ok", "operation": operation, "value": float(result), "unit": None}
    except (ValueError, InvalidOperation) as e:
        return {"status": "error", "operation": operation, "value": None, "reason": str(e)}

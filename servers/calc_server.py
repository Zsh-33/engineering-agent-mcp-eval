"""Independent MCP process: constrained numerical operations over stdio."""
from pathlib import Path
import sys
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp.server.fastmcp import FastMCP
from engineering.calculator import calculate

mcp = FastMCP("engineering-calculator")


@mcp.tool()
def compute_number(operation: Literal["subtract", "multiply", "convert_current"],
                   a: float, b: float | None = None,
                   from_unit: str = "", to_unit: str = "") -> str:
    """Perform a-b, a*b, or convert current a from from_unit to to_unit.
    Current units: A, mA, uA (microampere). Use numbers returned by lookup_spec.
    For subtraction/multiplication, provide a and b; unit is assigned by caller.
    """
    import json
    return json.dumps(calculate(operation, a, b, from_unit, to_unit), ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport="stdio")

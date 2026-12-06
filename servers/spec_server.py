"""Independent MCP process: read-only device catalog lookup over stdio."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp.server.fastmcp import FastMCP
from engineering.specs import lookup

mcp = FastMCP("catalog-specifications")


@mcp.tool()
def lookup_spec(part: str, field: str) -> str:
    """Query the local device catalog by exact part and field.
    Fields: vin_min_v, vin_max_v, iout_max_a, iq_typ_ma. For an unavailable
    field, pass its requested name so that the source can explicitly report
    insufficient information. Returns status, value, unit and source URL.
    """
    import json
    return json.dumps(lookup(part, field), ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport="stdio")

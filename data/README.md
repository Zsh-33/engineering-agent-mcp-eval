# Data and provenance

The corpus is a manually curated **structured extraction of public product-catalog facts** from Texas Instruments' product pages, not a PDF corpus and not a hardware design recommendation. Each raw cell carries its original unit. No datasheet text, design files, copyrighted figures, user data or company-internal data are copied.

| Part | Source |
|---|---|
| TPS7A02 | https://www.ti.com/product/TPS7A02 |
| TPS7A05 | https://www.ti.com/product/TPS7A05 |
| TPS7A20 | https://www.ti.com/product/TPS7A20 |
| TLV755P | https://www.ti.com/product/TLV755P |
| LP5907 | https://www.ti.com/product/LP5907 |
| TLV767 | https://www.ti.com/product/TLV767 |
| LM1117 | https://www.ti.com/product/LM1117 |
| TPS7A49 | https://www.ti.com/product/TPS7A49 |

Catalog fields reviewed on 2026-12-06: Vin minimum/maximum (V), maximum Iout (A), typical Iq (mA). The values are catalog-level summaries; exact conditions and variant-specific ratings must be checked in a full datasheet for any physical application.

- `catalog_raw.csv`: normalized transcription with units, URLs, access date.
- `catalog.json`: typed numeric values serialized as decimal strings; only this corpus is available to the MCP lookup server.
- `dev.jsonl`: 12 templated questions for two parts (TPS7A02 and LM1117).
- `test.jsonl`: 36 templated questions for the other six parts.
- Every device contributes two lookup questions, two current-unit conversions, one input-voltage range-width calculation, and one question requiring rejection because the field is absent from this **curated corpus**. Missing does not mean TI has no such data.
- Reference values are derived with Decimal from the raw table and fixed formulas, independently of calculator implementation. The live model receives the question only, not the answer keys.
- The benchmark has shared templates and a small number of devices. It is intended for a learning portfolio and reproducibility checks, not a general model capability claim.

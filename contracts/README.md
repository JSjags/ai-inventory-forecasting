# contracts/

Shared, machine-readable agreements between services and between code and thesis.

- `restock_golden_cases.json`: restock test vectors (thesis worked examples + two derived cases). Go and Python tests must both reproduce every `expected` field. Includes the service-level to z table.
- `assumptions.yaml`: Chapter 3 values awaiting Jesse's confirmation (OPEN_QUESTIONS section A). Read them from config, never hard-code; never change a `value`.
- Later: shared seasonal-naive vectors (E09), OpenAPI copies are in `docs/api/`.

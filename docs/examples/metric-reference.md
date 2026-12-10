<!-- Example only, not built (mkdocs.yml exclude_docs). Copy the shape into concepts/ and reference/metrics.md. -->

# Metrics (example)

## Training load

| Field | Value |
|---|---|
| Definition | Sum of session load over the last 7 days |
| Formula | `sum(duration_min × RPE)` |
| Unit | AU (arbitrary units) |
| Good | Within ±10 % of the 4-week average |
| Since | 0.1.0 |
| Code | `src/example/metrics.py::training_load` |

Plain-language explanation: [Concepts › Training load](metric-concept.md).

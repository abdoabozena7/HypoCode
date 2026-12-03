from __future__ import annotations

from telemparse.coercer import TelemetryRow, coerce_row
from telemparse.lexer import split_csv_record


def ingest_csv_batch(raw_csv: str) -> list[TelemetryRow]:
    lines = [ln for ln in raw_csv.splitlines() if ln.strip()]
    if not lines:
        return []
    headers = [h.strip() for h in split_csv_record(lines[0])]
    results: list[TelemetryRow] = []
    for line_no, raw_line in enumerate(lines[1:], start=2):
        values = split_csv_record(raw_line)
        if len(values) != len(headers):
            raise ValueError(
                f"Line {line_no}: expected {len(headers)} columns, got {len(values)}"
            )
        mapped = dict(zip(headers, values))
        results.append(coerce_row(mapped))
    return results

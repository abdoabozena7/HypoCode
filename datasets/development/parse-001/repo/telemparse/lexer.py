from __future__ import annotations


def split_csv_record(line: str, delimiter: str = ",") -> list[str]:
    fields: list[str] = []
    buf: list[str] = []
    in_quotes = False
    escaped = False

    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_quotes = not in_quotes
            continue
        if ch == delimiter and not in_quotes:
            fields.append("".join(buf))
            buf = []
            continue
        buf.append(ch)

    if in_quotes:
        raise ValueError(f"Unterminated quoted field in CSV line: {line!r}")

    fields.append("".join(buf))
    return fields

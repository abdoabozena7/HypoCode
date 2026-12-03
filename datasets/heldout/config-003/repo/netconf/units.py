from __future__ import annotations


def parse_duration_ms(raw: str | int | float) -> int:
    if isinstance(raw, (int, float)):
        if raw <= 0:
            raise ValueError("Duration must be positive")
        return int(round(raw))

    token = raw.strip().lower()
    if token.endswith("ms"):
        val = float(token[:-2].strip())
        ms = int(round(val))
    elif token.endswith("m"):
        val = float(token[:-1].strip())
        ms = int(round(val * 60_000))
    elif token.endswith("s"):
        val = float(token[:-1].strip())
        ms = int(round(val * 1_000))
    else:
        ms = int(round(float(token)))

    if ms <= 0:
        raise ValueError("Duration must be positive")
    return ms


def parse_duration_seconds(raw: str | int | float) -> float:
    return parse_duration_ms(raw) / 1_000.0

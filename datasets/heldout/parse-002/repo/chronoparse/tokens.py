from __future__ import annotations

import re

_ISO_RE = re.compile(
    r"^(?P<dt>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?P<tz>Z|[+-]\d{2}:?\d{2})$"
)


def split_datetime_and_tz(raw: str) -> tuple[str, str]:
    cleaned = raw.strip()
    match = _ISO_RE.match(cleaned)
    if match is None:
        raise ValueError(f"Invalid ISO-8601 timestamp: {raw!r}")
    return match.group("dt").replace(" ", "T"), match.group("tz")

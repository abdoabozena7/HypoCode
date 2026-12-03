from __future__ import annotations


def parse_offset_seconds(tz_token: str) -> int:
    if tz_token == "Z":
        return 0
    compact = tz_token.replace(":", "")
    if len(compact) != 5 or compact[0] not in ("+", "-"):
        raise ValueError(f"Malformed timezone offset: {tz_token!r}")

    signed_hours = int(compact[:3])
    minutes = int(compact[3:])
    if abs(signed_hours) > 14 or minutes >= 60:
        raise ValueError(f"Timezone offset out of range: {tz_token!r}")

    return signed_hours * 3600 + minutes * 60

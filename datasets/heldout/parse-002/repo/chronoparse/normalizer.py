from __future__ import annotations

from datetime import datetime, timedelta, timezone

from chronoparse.tokens import split_datetime_and_tz
from chronoparse.tzoffset import parse_offset_seconds


def parse_epoch_seconds(raw: str) -> int:
    dt_part, tz_part = split_datetime_and_tz(raw)
    naive = datetime.strptime(dt_part, "%Y-%m-%dT%H:%M:%S")
    offset_sec = parse_offset_seconds(tz_part)
    tz = timezone(timedelta(seconds=offset_sec))
    aware = naive.replace(tzinfo=tz)
    return int(aware.astimezone(timezone.utc).timestamp())


def normalize_iso_to_utc(raw: str) -> str:
    epoch = parse_epoch_seconds(raw)
    utc_dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LeaderboardItem:
    item_id: str
    score: int
    label: str = ""


def sort_leaderboard(
    items: list[LeaderboardItem],
    descending_score: bool = True,
) -> list[LeaderboardItem]:
    if descending_score:
        return sorted(items, key=lambda it: (-it.score, it.item_id))
    return sorted(items, key=lambda it: (it.score, it.item_id))

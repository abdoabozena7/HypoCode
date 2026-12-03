from __future__ import annotations

from dataclasses import dataclass

from cursorpage.cursor import decode_cursor, encode_cursor
from cursorpage.sorter import LeaderboardItem, sort_leaderboard


@dataclass(frozen=True)
class Page:
    items: list[LeaderboardItem]
    next_cursor: str | None


def _is_strictly_after(
    item: LeaderboardItem,
    cursor_score: int,
    cursor_id: str,
    descending_score: bool,
) -> bool:
    if descending_score:
        if item.score != cursor_score:
            return item.score < cursor_score
        return item.item_id < cursor_id
    if item.score != cursor_score:
        return item.score > cursor_score
    return item.item_id > cursor_id


class KeysetPaginator:
    def __init__(self, items: list[LeaderboardItem], descending_score: bool = True) -> None:
        self._descending = descending_score
        self._ordered = sort_leaderboard(items, descending_score=descending_score)

    def fetch_page(self, limit: int, after_cursor: str | None = None) -> Page:
        if limit <= 0:
            raise ValueError("limit must be >= 1")

        if after_cursor is None:
            candidates = self._ordered
        else:
            c_score, c_id = decode_cursor(after_cursor)
            candidates = [
                it
                for it in self._ordered
                if _is_strictly_after(it, c_score, c_id, self._descending)
            ]

        slice_items = candidates[:limit]
        has_more = len(candidates) > limit
        next_tok = (
            encode_cursor(slice_items[-1].score, slice_items[-1].item_id)
            if has_more and slice_items
            else None
        )
        return Page(items=slice_items, next_cursor=next_tok)

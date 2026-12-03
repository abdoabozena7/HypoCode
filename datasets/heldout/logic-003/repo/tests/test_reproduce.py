from cursorpage import KeysetPaginator, LeaderboardItem


def test_unique_scores_paginate_cleanly() -> None:
    items = [
        LeaderboardItem("u1", 300),
        LeaderboardItem("u2", 200),
        LeaderboardItem("u3", 100),
    ]
    paginator = KeysetPaginator(items, descending_score=True)
    p1 = paginator.fetch_page(limit=2)
    p2 = paginator.fetch_page(limit=2, after_cursor=p1.next_cursor)
    assert [x.item_id for x in p1.items] + [x.item_id for x in p2.items] == ["u1", "u2", "u3"]
    assert p2.next_cursor is None


def test_tied_scores_across_page_boundary_visit_all_items_in_order() -> None:
    items = [
        LeaderboardItem("item-d", 100),
        LeaderboardItem("item-a", 100),
        LeaderboardItem("item-c", 100),
        LeaderboardItem("item-b", 100),
        LeaderboardItem("item-e", 80),
    ]
    paginator = KeysetPaginator(items, descending_score=True)

    seen: list[str] = []
    cursor: str | None = None
    while True:
        page = paginator.fetch_page(limit=2, after_cursor=cursor)
        seen.extend(it.item_id for it in page.items)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor

    assert seen == ["item-a", "item-b", "item-c", "item-d", "item-e"]

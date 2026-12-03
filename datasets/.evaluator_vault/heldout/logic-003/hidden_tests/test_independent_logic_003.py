from cursorpage import KeysetPaginator, LeaderboardItem


def test_every_page_size_yields_complete_non_overlapping_sequence() -> None:
    dataset = [
        LeaderboardItem("k3", 50),
        LeaderboardItem("k1", 90),
        LeaderboardItem("k4", 50),
        LeaderboardItem("k2", 90),
        LeaderboardItem("k5", 50),
        LeaderboardItem("k6", 10),
        LeaderboardItem("k0", 90),
    ]
    expected = ["k0", "k1", "k2", "k3", "k4", "k5", "k6"]

    for page_size in (1, 2, 3, 4, 7, 10):
        paginator = KeysetPaginator(dataset, descending_score=True)
        collected: list[str] = []
        cur = None
        steps = 0
        while True:
            steps += 1
            assert steps <= 20
            pg = paginator.fetch_page(limit=page_size, after_cursor=cur)
            collected.extend(x.item_id for x in pg.items)
            if pg.next_cursor is None:
                break
            cur = pg.next_cursor
        assert collected == expected


def test_ascending_score_mode_also_preserves_tiebreaker_order() -> None:
    dataset = [
        LeaderboardItem("b", 10),
        LeaderboardItem("a", 10),
        LeaderboardItem("d", 20),
        LeaderboardItem("c", 20),
    ]
    paginator = KeysetPaginator(dataset, descending_score=False)
    p1 = paginator.fetch_page(limit=1)
    p2 = paginator.fetch_page(limit=2, after_cursor=p1.next_cursor)
    p3 = paginator.fetch_page(limit=2, after_cursor=p2.next_cursor)
    assert [x.item_id for x in p1.items + p2.items + p3.items] == ["a", "b", "c", "d"]
    assert p3.next_cursor is None


def test_empty_dataset_returns_none_cursor() -> None:
    pg = KeysetPaginator([], descending_score=True).fetch_page(limit=5)
    assert pg.items == []
    assert pg.next_cursor is None

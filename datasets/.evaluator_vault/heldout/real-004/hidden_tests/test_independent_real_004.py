from youtube_dl.utils import match_str


def test_match_str_boolean_and_non_boolean_combinations() -> None:
    assert match_str("is_live & view_count > 10", {"is_live": True, "view_count": 50}) is True
    assert match_str("is_live & view_count > 10", {"is_live": False, "view_count": 50}) is False
    assert match_str("!is_live & view_count > 10", {"is_live": False, "view_count": 50}) is True
    assert match_str("uploader", {"uploader": ""}) is True
    assert match_str("!uploader", {"uploader": ""}) is False
    assert match_str("duration", {"duration": 0}) is True
    assert match_str("!duration", {"duration": 0}) is False

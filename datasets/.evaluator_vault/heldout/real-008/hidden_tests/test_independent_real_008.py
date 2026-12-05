import json
from youtube_dl.utils import js_to_json


def test_js_to_json_scientific_notation_exponents() -> None:
    raw_js = "{pos: 1.25e4, neg: -7.5E-2, plus_exp: 3e+3, arr: [1E0, -2e2, 0.5e1]}"
    parsed = json.loads(js_to_json(raw_js))
    assert parsed["pos"] == 12500.0
    assert parsed["neg"] == -0.075
    assert parsed["plus_exp"] == 3000.0
    assert parsed["arr"] == [1.0, -200.0, 5.0]


def test_js_to_json_identifiers_starting_with_e_still_quoted() -> None:
    raw_js = "{e: 10, event: 'play', ErrorFlag: false, e9_key: true, end: null}"
    parsed = json.loads(js_to_json(raw_js))
    assert parsed == {
        "e": 10,
        "event": "play",
        "ErrorFlag": False,
        "e9_key": True,
        "end": None,
    }


def test_js_to_json_mixed_comments_hex_and_scientific_floats() -> None:
    raw_js = """{
        /* bitrate & timing */
        hex_id: 0x10,
        tiny_delta: -9.0e-8,
        entries: [{scale: 2.0E2, enabled: true},]
    }"""
    parsed = json.loads(js_to_json(raw_js))
    assert parsed["hex_id"] == 16
    assert abs(parsed["tiny_delta"] - (-9.0e-8)) < 1e-15
    assert parsed["entries"] == [{"scale": 200.0, "enabled": True}]

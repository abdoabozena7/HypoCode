import os
from youtube_dl import YoutubeDL


def test_prepare_filename_never_expands_env_vars_from_metadata() -> None:
    env_key = "YTDL_IND_TEST_SECRET"
    prev = os.environ.get(env_key)
    os.environ[env_key] = "LEAKED_ENV_TOKEN"
    try:
        ydl = YoutubeDL({"outtmpl": "%(uploader)s - %(title)s.%(ext)s"})
        info = {
            "id": "vid1",
            "uploader": f"${env_key}",
            "title": f"%{env_key}%",
            "ext": "mp4",
        }
        result = ydl.prepare_filename(info)
        assert "LEAKED_ENV_TOKEN" not in result
        assert f"${env_key}" in result
        assert f"%{env_key}%" in result
    finally:
        if prev is None:
            os.environ.pop(env_key, None)
        else:
            os.environ[env_key] = prev


def test_prepare_filename_preserves_double_percent_escapes_in_template() -> None:
    ydl = YoutubeDL({"outtmpl": "%%(title)s_%%_%(id)s.%(ext)s"})
    result = ydl.prepare_filename({"id": "99", "title": "ignored", "ext": "webm"})
    assert result == "%(title)s_%_99.webm"


def test_prepare_filename_expands_template_env_var_but_keeps_metadata_literal() -> None:
    tmpl_key = "YTDL_IND_OUT_PREFIX"
    meta_key = "YTDL_IND_META_TOKEN"
    prev_tmpl = os.environ.get(tmpl_key)
    prev_meta = os.environ.get(meta_key)
    os.environ[tmpl_key] = "prefix_tag"
    os.environ[meta_key] = "SHOULD_NOT_EXPAND"
    try:
        ydl = YoutubeDL({"outtmpl": f"${{{tmpl_key}}}_%(title)s.%(ext)s"})
        result = ydl.prepare_filename(
            {"id": "7", "title": f"clip_${meta_key}", "ext": "mkv"}
        )
        assert result == f"prefix_tag_clip_${meta_key}.mkv"
        assert "SHOULD_NOT_EXPAND" not in result
    finally:
        if prev_tmpl is None:
            os.environ.pop(tmpl_key, None)
        else:
            os.environ[tmpl_key] = prev_tmpl
        if prev_meta is None:
            os.environ.pop(meta_key, None)
        else:
            os.environ[meta_key] = prev_meta

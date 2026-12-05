from pathlib import Path

from youtube_dl.postprocessor.ffmpeg import FFmpegSubtitlesConvertorPP
from youtube_dl.utils import dfxp2srt, subtitles_filename


class _StubDownloader:
    def __init__(self, missing_ffmpeg_path: str) -> None:
        self.params = {"ffmpeg_location": missing_ffmpeg_path}
        self.screens: list[str] = []
        self.warnings: list[str] = []

    def to_screen(self, msg: str) -> None:
        self.screens.append(msg)

    def report_warning(self, msg: str) -> None:
        self.warnings.append(msg)


def test_dfxp2srt_parses_utf16_and_utf8_subtitle_bytes() -> None:
    utf16_payload = """<?xml version="1.0" encoding="UTF-16"?>
    <tt xmlns="http://www.w3.org/ns/ttml" xml:lang="ja">
      <body>
        <div>
          <p begin="00:00:01.250" end="00:00:03.500">字幕テスト</p>
          <p begin="00:00:04.000" end="00:00:05.750">Café naïve</p>
        </div>
      </body>
    </tt>""".encode("utf-16")

    srt = dfxp2srt(utf16_payload)
    assert isinstance(srt, str)
    assert "1\n00:00:01,250 --> 00:00:03,500\n字幕テスト\n\n" in srt
    assert "2\n00:00:04,000 --> 00:00:05,750\nCafé naïve\n\n" in srt


def test_dfxp2srt_rewrites_legacy_ttaf1_and_style_namespaces_on_bytes() -> None:
    legacy_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <tt xmlns="http://www.w3.org/2006/10/ttaf1" xmlns:tts="http://www.w3.org/ns/ttml#style">
      <body>
        <div>
          <p begin="0" end="2" tts:color="yellow">Legacy caption</p>
        </div>
      </body>
    </tt>""".encode("utf-8")

    srt = dfxp2srt(legacy_payload)
    assert "00:00:00,000 --> 00:00:02,000" in srt
    assert "Legacy caption" in srt


def test_ffmpeg_subtitles_convertor_pp_reads_raw_utf16_dfxp_and_writes_utf8_srt(
    tmp_path: Path,
) -> None:
    video_path = str(tmp_path / "lecture.mp4")
    dfxp_path = Path(subtitles_filename(video_path, "en", "dfxp"))
    srt_path = Path(subtitles_filename(video_path, "en", "srt"))

    raw_utf16_dfxp = """<?xml version="1.0" encoding="UTF-16"?>
    <tt xmlns="http://www.w3.org/ns/ttml" xml:lang="en">
      <body>
        <div>
          <p begin="00:00:00.500" end="00:00:02.000">Opening line</p>
          <p begin="00:00:02.500" end="00:00:04.000">東京セッション</p>
        </div>
      </body>
    </tt>""".encode("utf-16")
    dfxp_path.write_bytes(raw_utf16_dfxp)

    downloader = _StubDownloader(str(tmp_path / "no_ffmpeg_needed"))
    pp = FFmpegSubtitlesConvertorPP(downloader=downloader, format="srt")
    info = {
        "filepath": video_path,
        "requested_subtitles": {
            "en": {"ext": "dfxp"},
        },
    }
    to_delete, updated_info = pp.run(info)
    assert str(dfxp_path) in to_delete
    assert srt_path.is_file()
    written_srt = srt_path.read_text(encoding="utf-8")
    assert "Opening line" in written_srt
    assert "東京セッション" in written_srt
    assert updated_info["requested_subtitles"]["en"]["ext"] == "srt"
    assert updated_info["requested_subtitles"]["en"]["data"] == written_srt

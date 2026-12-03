from youtube_dl.compat import compat_etree_fromstring
from youtube_dl.extractor.common import InfoExtractor


class _MinimalDownloader(object):
    def __init__(self) -> None:
        self.params: dict[str, object] = {}

    def report_warning(self, _msg: str) -> None:
        pass


def test_parse_mpd_formats_preserves_distinct_streams_with_identical_rep_id() -> None:
    mpd_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" mediaPresentationDuration="PT10S" type="static">
  <Period duration="PT10S">
    <AdaptationSet mimeType="audio/mp4">
      <SegmentTemplate media="audio_$Number$.m4s" initialization="audio_init.mp4" duration="2" startNumber="1"/>
      <Representation id="dup_stream_1" codecs="mp4a.40.2" bandwidth="64000" audioSamplingRate="48000"/>
    </AdaptationSet>
    <AdaptationSet mimeType="video/mp4">
      <SegmentTemplate media="video_$Number$.m4s" initialization="video_init.mp4" duration="2" startNumber="1"/>
      <Representation id="dup_stream_1" codecs="avc1.4d401f" bandwidth="850000" width="1280" height="720"/>
    </AdaptationSet>
  </Period>
</MPD>
"""
    ie = InfoExtractor(_MinimalDownloader())
    formats = ie._parse_mpd_formats(
        compat_etree_fromstring(mpd_xml),
        mpd_url="http://example.invalid/live/manifest.mpd",
    )
    matching = [f for f in formats if f.get("format_id") == "dup_stream_1"]
    assert len(matching) == 2
    audio_entries = [f for f in matching if f.get("vcodec") == "none"]
    video_entries = [f for f in matching if f.get("acodec") == "none"]
    assert len(audio_entries) == 1
    assert len(video_entries) == 1
    assert audio_entries[0]["acodec"] == "mp4a.40.2"
    assert video_entries[0]["vcodec"] == "avc1.4d401f"
    assert video_entries[0]["width"] == 1280
    assert video_entries[0]["height"] == 720

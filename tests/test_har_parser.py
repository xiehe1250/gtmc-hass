from pathlib import Path
from tools.har_parser import parse_har_file, extract_entries, build_http_schema, detect_ws_channels


def test_har_parser_sample():
    base = Path(__file__).resolve().parents[1]
    har = parse_har_file(base / "samples" / "sample.har")
    entries = extract_entries(har)
    schema = build_http_schema(entries)
    ws = detect_ws_channels(entries)
    assert any(ep["method"] == "GET" for ep in schema["endpoints"])  # noqa: SIM103
    assert "wss://api.example.dev/device/123/ws" in ws


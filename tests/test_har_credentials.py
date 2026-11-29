"""Tests for HAR credential extraction (tools/credential_extractor.py)."""
import json
from pathlib import Path

from tools.credential_extractor import extract_credentials


def _har_with(entry_url: str, auth: str | None, uid: str | None,
              body: str | None = None, query: list | None = None) -> dict:
    req_headers = []
    if auth:
        req_headers.append({"name": "Authorization", "value": auth})
    if uid:
        req_headers.append({"name": "userId", "value": uid})
    return {
        "log": {
            "entries": [
                {
                    "request": {
                        "method": "POST",
                        "url": entry_url,
                        "headers": req_headers,
                        "postData": {"text": body} if body else {},
                        "queryString": query or [],
                    },
                    "response": {"status": 200, "content": {"mimeType": "application/json"}},
                }
            ]
        }
    }


def test_extract_full_from_body():
    har = _har_with(
        "https://carapp.gtmc.com.cn/api/vhcApp/newApp/servicePage/getRealTimeCondition",
        "Bearer abc123", "user-42",
        body=json.dumps({"phone": "13800138000", "vin": "LSJW1234567890123"}),
    )
    out = extract_credentials(har)
    assert out["token"] == "Bearer abc123"
    assert out["user_id"] == "user-42"
    assert out["phone"] == "13800138000"
    assert out["vins"] == ["LSJW1234567890123"]
    assert out["requests_matched"] == 1
    assert out["errors"] == []


def test_extract_phone_vin_from_query():
    har = _har_with(
        "https://carapp.gtmc.com.cn/api/vhcApp/vhcNet/getVhcPositionInfo",
        "Bearer tok", "u1",
        query=[{"name": "phone", "value": "13900001111"},
               {"name": "vin", "value": "abc12345678901234"}],
    )
    out = extract_credentials(har)
    assert out["phone"] == "13900001111"
    assert out["vins"] == ["ABC12345678901234"]  # 统一大写


def test_extract_multiple_tokens_picks_most_used():
    e1 = _har_with(
        "https://carapp.gtmc.com.cn/api/vhcApp/x", "Bearer rare", "u",
        body=json.dumps({"phone": "13800138000", "vin": "V1234567890123456"}))
    e2 = _har_with(
        "https://carapp.gtmc.com.cn/api/vhcApp/y", "Bearer common", "u",
        body=json.dumps({"phone": "13800138000", "vin": "V2234567890123456"}))
    e2["log"]["entries"] = e2["log"]["entries"] * 3
    har = {"log": {"entries": e1["log"]["entries"] + e2["log"]["entries"]}}
    out = extract_credentials(har)
    assert out["token"] == "Bearer common"
    assert sorted(out["vins"]) == ["V1234567890123456", "V2234567890123456"]


def test_no_token_reports_error():
    har = _har_with("https://carapp.gtmc.com.cn/api/vhcApp/x", None, None)
    out = extract_credentials(har)
    assert out["token"] is None
    assert out["requests_matched"] == 0
    assert any("Authorization" in e for e in out["errors"])


def test_ignores_non_gtmc_hosts():
    har = _har_with("https://api.example.com/api/vhcApp/x", "Bearer x", "u")
    out = extract_credentials(har)
    assert out["token"] is None
    assert out["requests_matched"] == 0


def test_multiple_vins_sorted():
    har = {"log": {"entries": [
        _har_with("https://carapp.gtmc.com.cn/api/vhcApp/a", "Bearer t", "u",
                  body=json.dumps({"vin": "ZEE12345678901234"}))["log"]["entries"][0],
        _har_with("https://carapp.gtmc.com.cn/api/vhcApp/b", "Bearer t", "u",
                  body=json.dumps({"vin": "AAA12345678901234"}))["log"]["entries"][0],
    ]}}
    out = extract_credentials(har)
    assert out["vins"] == ["AAA12345678901234", "ZEE12345678901234"]

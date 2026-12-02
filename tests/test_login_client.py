"""Tests for the GTMC auto-login client (login_client.py)."""
import base64
import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "login_client",
    Path(__file__).parent.parent / "custom_components/har_device/client/login_client.py",
)
login_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(login_client)
GtmcLoginClient = login_client.GtmcLoginClient
_sign_headers = login_client._sign_headers


def test_sign_headers_shape():
    h = _sign_headers(phone="13800000000", jwt="tok", user_id="42", uuid="u1")
    assert h["appVersion"] == "6.36.0"
    assert h["fyxDevice"] == "1"
    assert h["internalTag"] == "internalTest"
    assert h["phone"] == "13800000000"
    assert h["userid"] == "42"
    assert h["uuid"] == "u1"
    assert h["Authorization"] == "tok"
    # signature = SHA1(secret + nonce + timestamp) 大写 40 位
    assert len(h["signature"]) == 40 and h["signature"].isupper()
    assert h["nonce"].isdigit()
    assert h["timestamp"].isdigit()


def _make_jwt(user_id: str, uuid: str) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(
        json.dumps({"userId": user_id, "uuid": uuid}).encode()
    ).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def test_login_with_code_parses_jwt(monkeypatch):
    client = GtmcLoginClient()
    jwt = _make_jwt("399325", "792334")

    class FakeResp:
        async def json(self, content_type=None):
            return {"body": {"jwt": jwt, "rData": {"resultCode": "1"}}}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class FakeSession:
        def post(self, *a, **kw):
            return FakeResp()

    async def fake_session(self):
        return FakeSession()

    import asyncio
    from unittest.mock import patch
    with patch.object(GtmcLoginClient, "_ensure_session", fake_session):
        res = asyncio.run(client.login_with_code("18910725628", "123456"))
    assert res["ok"] is True
    assert res["jwt"] == jwt
    assert res["user_id"] == "399325"
    assert res["uuid"] == "792334"


def test_login_with_code_wrong_code(monkeypatch):
    client = GtmcLoginClient()

    class FakeResp:
        async def json(self, content_type=None):
            return {"body": {"jwt": "", "rData": {"errCode": "1005", "errMsg": "验证码错误"}}}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class FakeSession:
        def post(self, *a, **kw):
            return FakeResp()

    import asyncio
    from unittest.mock import patch

    async def fake_session(self):
        return FakeSession()

    with patch.object(GtmcLoginClient, "_ensure_session", fake_session):
        res = asyncio.run(client.login_with_code("18910725628", "000000"))
    assert res["ok"] is False
    assert "验证码错误" in res["err"]


def test_send_check_code_rate_limited(monkeypatch):
    client = GtmcLoginClient()

    class FakeResp:
        async def json(self, content_type=None):
            return {"errCode": "1029", "resultCode": "0", "errMsg": "当前获取验证码的用户较多，请稍后再试。"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class FakeSession:
        def post(self, *a, **kw):
            return FakeResp()

    import asyncio
    from unittest.mock import patch

    async def fake_session(self):
        return FakeSession()

    with patch.object(GtmcLoginClient, "_ensure_session", fake_session):
        res = asyncio.run(client.send_check_code("18910725628"))
    assert res["sent"] is False
    assert "频繁" in res["err"]

"""从 HAR 文件文本提取 GTMC 凭据（供 config_flow 在 HA 内调用）。

与 tools/credential_extractor.py 同一套逻辑，这里不依赖文件系统，
直接接收 HAR 的 JSON 文本。放 custom_components 内是因为 HA 配置流
无法 import 集成外的包。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

BASE_URL_HOST = "carapp.gtmc.com.cn"
API_MARKERS = ("/api/vhcApp/",)


def _iter_header(headers: Any) -> List[Dict[str, str]]:
    if isinstance(headers, list):
        return [h for h in headers if isinstance(h, dict) and h.get("name")]
    if isinstance(headers, dict):
        return [{"name": k, "value": v} for k, v in headers.items()]
    return []


def _find_header(headers: Any, name: str) -> Optional[str]:
    low = name.lower()
    for h in _iter_header(headers):
        if h.get("name", "").lower() == low:
            return h.get("value")
    return None


def extract_credentials_from_text(har_text: str) -> Dict[str, Any]:
    """解析 HAR 文本，返回与 tools/credential_extractor 相同结构的字典。"""
    errors: List[str] = []
    out: Dict[str, Any] = {
        "token": None,
        "user_id": None,
        "phone": None,
        "vins": [],
        "base_url": f"https://{BASE_URL_HOST}",
        "requests_matched": 0,
        "errors": errors,
    }
    try:
        har = json.loads(har_text)
    except Exception as e:
        errors.append(f"HAR JSON 解析失败: {e}")
        return out

    entries = har.get("log", {}).get("entries", [])
    if not entries:
        errors.append("HAR 中没有 entries（抓包可能为空）")
        return out

    tokens: Dict[str, int] = {}
    user_ids: Dict[str, int] = {}
    phones: Dict[str, int] = {}
    vins: set = set()

    for e in entries:
        req = e.get("request") or {}
        url = req.get("url") or ""
        if BASE_URL_HOST not in url:
            continue

        headers = req.get("headers")
        body_text = (req.get("postData") or {}).get("text") or ""

        is_api = any(m in url for m in API_MARKERS)
        auth = _find_header(headers, "Authorization")
        if is_api and auth:
            tokens[auth] = tokens.get(auth, 0) + 1
            out["requests_matched"] += 1

        uid = _find_header(headers, "userId")
        if uid:
            user_ids[uid] = user_ids.get(uid, 0) + 1

        phone = None
        vin = None
        if body_text:
            try:
                body = json.loads(body_text)
                if isinstance(body, dict):
                    phone = body.get("phone")
                    vin = body.get("vin")
            except Exception:
                pass
        if not phone or not vin:
            for q in req.get("queryString") or []:
                if q.get("name") == "phone":
                    phone = phone or q.get("value")
                if q.get("name") == "vin":
                    vin = vin or q.get("value")

        if phone and isinstance(phone, str) and re.fullmatch(r"1\d{10}", phone):
            phones[phone] = phones.get(phone, 0) + 1
        if vin and isinstance(vin, str) and len(vin) == 17:
            vins.add(vin.upper())

    if tokens:
        out["token"] = max(tokens, key=tokens.get)
    else:
        errors.append(
            "未找到 Authorization 头。请确认抓包时 app 已登录，"
            f"并访问过 {BASE_URL_HOST} 的车辆状态页"
        )
    if user_ids:
        out["user_id"] = max(user_ids, key=user_ids.get)
    else:
        errors.append("未找到 userId 头（可手动填写）")
    if phones:
        out["phone"] = max(phones, key=phones.get)
    if vins:
        out["vins"] = sorted(vins)
    else:
        errors.append("未找到 VIN（可打开 app 首页后停止抓包重试，或手动填写）")

    return out

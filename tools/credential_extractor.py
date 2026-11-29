"""从 HAR 抓包文件提取 GTMC (丰云行) 集成所需的全部凭据。

用户只需在手机抓一次包（推荐用 Stream / HTTP Catcher / mitmproxy），
导出 HAR 后在 HA 集成配置时上传，无需再手抄 token/userId/VIN。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

BASE_URL_HOST = "carapp.gtmc.com.cn"

# 车辆状态接口路径（用于定位有效的 Authorization 头）
API_MARKERS = (
    "/api/vhcApp/",
)


def _iter_header(headers: Any) -> List[Dict[str, str]]:
    """HAR headers 可能是 [{name,value}] 或 dict。统一为 dict 列表。"""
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


def extract_credentials(har: Dict[str, Any]) -> Dict[str, Any]:
    """从 HAR 对象中提取 phone/vin/user_id/token。

    Returns:
        {
          "token": "Bearer xxx" 或 "xxx",
          "user_id": "...",
          "phone": "...",
          "vins": ["..."],         # 抓包中出现的全部 VIN
          "base_url": "https://carapp.gtmc.com.cn",
          "requests_matched": 3,   # 命中的业务请求数（越多越可信）
          "errors": ["..."],       # 调试信息
        }
        若无法提取则各字段为 None 并在 errors 中说明原因。
    """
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

    entries = har.get("log", {}).get("entries", [])
    if not entries:
        errors.append("HAR 中没有 entries（抓包可能为空）")
        return out

    tokens: Dict[str, int] = {}       # token -> 命中次数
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

        # phone/vin 主要在 POST body；GET 则在 query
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

    if not tokens:
        errors.append(
            "未找到 Authorization 头。请确认抓包时 app 处于登录态，"
            f"且访问过 {BASE_URL_HOST} 的车辆状态接口"
        )
    else:
        out["token"] = max(tokens, key=tokens.get)

    if user_ids:
        out["user_id"] = max(user_ids, key=user_ids.get)
    else:
        errors.append("未找到 userId 头（部分抓包工具不记录自定义头，可手填）")

    if phones:
        out["phone"] = max(phones, key=phones.get)
    if vins:
        out["vins"] = sorted(vins)
    else:
        errors.append("未在请求中找到 VIN（可打开 app 首页/车辆页后停止抓包重试）")

    return out


def extract_from_file(path: str) -> Dict[str, Any]:
    """从 HAR 文件路径提取凭据（供工具命令行使用）。"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        har = json.load(f)
    return extract_credentials(har)

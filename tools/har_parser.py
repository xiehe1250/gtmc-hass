from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


def parse_har_file(path: Path) -> Dict[str, Any]:
    """Parse a HAR file and return its JSON object."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def extract_entries(har: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract entries with normalized fields from HAR JSON."""
    log = har.get("log", {})
    raw_entries = log.get("entries", [])
    entries: List[Dict[str, Any]] = []
    for e in raw_entries:
        req = e.get("request", {})
        res = e.get("response", {})
        content = res.get("content", {})
        entries.append(
            {
                "startedDateTime": e.get("startedDateTime"),
                "time": e.get("time"),
                "serverIPAddress": e.get("serverIPAddress"),
                "request": {
                    "method": req.get("method"),
                    "url": req.get("url"),
                    "headers": req.get("headers", []),
                    "queryString": req.get("queryString", []),
                    "cookies": req.get("cookies", []),
                    "postData": req.get("postData"),
                },
                "response": {
                    "status": res.get("status"),
                    "statusText": res.get("statusText"),
                    "headers": res.get("headers", []),
                    "content": {
                        "mimeType": content.get("mimeType"),
                        "text": content.get("text"),
                        "size": content.get("size"),
                    },
                },
                "_resourceType": e.get("_resourceType"),
            }
        )
    return entries


def infer_host(url: str) -> Optional[str]:
    """Infer host from URL string."""
    try:
        from urllib.parse import urlparse

        p = urlparse(url)
        if not p.scheme or not p.netloc:
            return None
        return f"{p.scheme}://{p.netloc}"
    except Exception:
        return None


def build_http_schema(entries: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Build HTTP endpoint schema from HAR entries."""
    endpoints: Dict[str, Dict[str, Any]] = {}
    hosts: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        req = e["request"]
        url = req.get("url") or ""
        host = infer_host(url)
        if host:
            hosts.setdefault(host, {"count": 0})
            hosts[host]["count"] += 1
        method = (req.get("method") or "").upper()
        path = url
        key = f"{method} {path}"
        if key not in endpoints:
            endpoints[key] = {
                "method": method,
                "url": url,
                "headers": req.get("headers") or [],
                "cookies": req.get("cookies") or [],
                "has_body": bool(req.get("postData")),
                "mime_response": e["response"]["content"].get("mimeType"),
                "status": e["response"].get("status"),
                "examples": [],
            }
        examples = endpoints[key]["examples"]
        example: Dict[str, Any] = {
            "query": req.get("queryString") or [],
            "request_body": (req.get("postData") or {}).get("text"),
            "response_body": e["response"]["content"].get("text"),
            "status": e["response"].get("status"),
        }
        if len(examples) < 5:
            examples.append(example)
    return {"hosts": hosts, "endpoints": list(endpoints.values())}


def detect_ws_channels(entries: Iterable[Dict[str, Any]]) -> List[str]:
    """Detect WebSocket endpoints from HAR entries."""
    channels: List[str] = []
    for e in entries:
        rtype = e.get("_resourceType")
        if rtype == "websocket":
            url = (e.get("request") or {}).get("url")
            if url and url not in channels:
                channels.append(url)
    return channels


def write_json(path: Path, data: Any) -> None:
    """Write JSON data to file path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def generate_from_har(input_paths: List[Path], output_dir: Path) -> Tuple[Path, Path]:
    """Generate http_schema.json and ws_channels.json from HAR files."""
    all_entries: List[Dict[str, Any]] = []
    for p in input_paths:
        har = parse_har_file(p)
        all_entries.extend(extract_entries(har))
    schema = build_http_schema(all_entries)
    ws = detect_ws_channels(all_entries)
    http_schema_path = output_dir / "http_schema.json"
    ws_channels_path = output_dir / "ws_channels.json"
    write_json(http_schema_path, schema)
    write_json(ws_channels_path, {"channels": ws})
    return http_schema_path, ws_channels_path


def _get_header(headers: List[Dict[str, Any]], name: str) -> Optional[str]:
    for h in headers:
        if str(h.get("name", "")).lower() == name.lower():
            return h.get("value")
    return None


def _extract_device_id_from_url(url: str) -> Optional[str]:
    try:
        from urllib.parse import urlparse

        p = urlparse(url)
        parts = [s for s in p.path.split("/") if s]
        for i, seg in enumerate(parts):
            if seg.lower() == "device" and i + 1 < len(parts):
                cand = parts[i + 1]
                if 1 <= len(cand) <= 64:
                    return cand
        return None
    except Exception:
        return None


def suggest_config_from_entries(entries: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    base_url: Optional[str] = None
    token: Optional[str] = None
    cookie: Optional[str] = None
    device_id: Optional[str] = None
    auth_type: str = "none"
    cookies_by_host: Dict[str, List[str]] = {}

    host_counts: Dict[str, int] = {}
    for e in entries:
        req = e.get("request", {})
        url = req.get("url") or ""
        host = infer_host(url)
        if host:
            host_counts[host] = host_counts.get(host, 0) + 1
        if host:
            cookies_by_host.setdefault(host, [])
        headers = req.get("headers") or []
        auth = _get_header(headers, "Authorization")
        if auth and not token:
            if auth.lower().startswith("bearer "):
                token = auth.split(" ", 1)[1]
                auth_type = "token"
        ck = _get_header(headers, "Cookie")
        if ck:
            cookies_by_host[host].append(ck)
            if not cookie:
                cookie = ck
                if auth_type == "none":
                    auth_type = "cookie"
        if not device_id:
            device_id = _extract_device_id_from_url(url) or device_id
    if host_counts and not base_url:
        base_url = sorted(host_counts.items(), key=lambda kv: kv[1], reverse=True)[0][0]
    return {
        "base_url": base_url,
        "auth_type": auth_type,
        "token": token,
        "cookie": cookie,
        "device_id": device_id,
        "cookies": cookies_by_host,
    }


def main() -> None:
    """CLI entry to generate schemas from HAR files under samples/."""
    base = Path(__file__).resolve().parent.parent
    samples_dir = base / "samples"
    out_dir = base / "schemas"
    inputs = sorted(samples_dir.glob("*.har"))
    if not inputs:
        return
    http_schema_path, ws_channels_path = generate_from_har(inputs, out_dir)
    entries: List[Dict[str, Any]] = []
    for p in inputs:
        har = parse_har_file(p)
        entries.extend(extract_entries(har))
    cfg = suggest_config_from_entries(entries)
    write_json(out_dir / "config_suggestion.json", cfg)


if __name__ == "__main__":
    main()

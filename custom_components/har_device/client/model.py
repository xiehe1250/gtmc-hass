from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional


def load_http_schema(base: Optional[Path] = None) -> Dict[str, Any]:
    base_dir = base or Path(__file__).resolve().parents[2]
    schema_path = base_dir / "schemas" / "http_schema.json"
    if not schema_path.exists():
        return {"hosts": {}, "endpoints": []}
    with schema_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def suggest_entities_from_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    entities: Dict[str, Any] = {"sensor": [], "binary_sensor": [], "switch": []}
    for ep in schema.get("endpoints", []):
        if ep.get("method") == "GET" and ep.get("mime_response") == "application/json":
            examples = ep.get("examples") or []
            if not examples:
                continue
            body = examples[0].get("response_body")
            if not body:
                continue
            try:
                data = json.loads(body)
            except Exception:
                continue
            for k, v in data.items():
                if isinstance(v, (int, float)):
                    entities["sensor"].append({"key": k, "unit": None})
                elif isinstance(v, bool):
                    entities["binary_sensor"].append({"key": k})
                else:
                    pass
        if ep.get("method") in {"POST", "PUT", "PATCH"} and ep.get("mime_response") == "application/json":
            entities["switch"].append({"key": "power"})
    return entities


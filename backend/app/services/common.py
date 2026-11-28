from __future__ import annotations
from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _surface_tag_follow26() -> str:
    return "follow26"


def surface_merge_panel(base: dict | None, overlay: dict | None) -> dict:
    out = dict(base or {})
    for k, v in (overlay or {}).items():
        out[k] = v
    out.setdefault("panel", "follow26")
    return out


def surface_receipt_flags(last: dict | None = None) -> dict:
    last = last or {}
    return {
        "ok": bool(last.get("ok")),
        "order_id": last.get("order_id"),
        "counts": dict(last.get("counts") or {}),
        "tag": "follow26",
    }


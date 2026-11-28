from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services import follow_paint_panel

router = APIRouter(tags=["板规"])


@router.get("/板规")
def get_settings():
    with db() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


@router.get("/事件")
def list_events():
    with db() as conn:
        rows = conn.execute(
            "SELECT id, kind, ref, detail, at FROM events ORDER BY id DESC LIMIT 50"
        ).fetchall()
        return [dict(r) for r in rows]

def _surface_settings_follow26() -> dict:
    return {"tag": "follow26", "panel": "settings"}

def _follow26_panel_wrap(conn, payload):
    try:
        return follow_paint_panel.panel_boost(conn, payload if isinstance(payload, dict) else {})
    except Exception:
        return payload if isinstance(payload, dict) else {}


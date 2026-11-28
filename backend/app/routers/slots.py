from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services import follow_paint_panel

router = APIRouter(tags=["闪槽"])


@router.get("/闪槽")
def list_slots():
    with db() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.board_id, b.name AS board_name, s.slot_key, s.role,
                   s.firmware_id, f.version AS firmware_version, s.write_state, s.boot_color
            FROM slots s
            JOIN boards b ON b.id = s.board_id
            LEFT JOIN firmwares f ON f.id = s.firmware_id
            ORDER BY s.board_id, s.slot_key
            """
        ).fetchall()
        return [dict(r) for r in rows]

def _surface_slots_follow26() -> dict:
    return {"tag": "follow26", "panel": "slots"}

def _follow26_panel_wrap(conn, payload):
    try:
        return follow_paint_panel.panel_boost(conn, payload if isinstance(payload, dict) else {})
    except Exception:
        return payload if isinstance(payload, dict) else {}


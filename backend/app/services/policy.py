"""回退拨「在途跟随」口径——动工前已钉死，只此一套真源。

选定架构：**收口当刻以板规现档为准（在途跟现档）**。

* 唯一真源：`rollback_policy`（mode / hold_sec / version）。拨杆界面、在途单、校验屏、
  拧档流水、审计事件五路都从它派生，不再各自存一份可被独立改写的「回退档观感」。
* 在途单（status=写闪中）：拧档时在同一笔事务内把回退档同步到所有在途单，并为每一单落一条
  `policy_follows` 跟随痕；`policy_flips` 记本次拧档的版本前后与随单数。读侧据此可重放
  「哪一单跟了哪一版」。
* 已收口单（status!=写闪中）：回退档在收口当刻冻结（`policy_frozen_at`），事后拧档**不得改写**。
  冻结档只读，校验屏按状态分列。
* 两臂不混：在途 = 跟现档（带可核痕）；已收口 = 跟冻结档（只读）。同一格既不许声称跟新档又不留痕。

## 收口证据臂（冻结证据臂）

收口只许钉死一锤：在收口那笔写事务里、落冻结戳之前，先把
`收口回执 ∪ 单内冻结戳 ∪ 校验屏跟随格 ∪ 拧档流水 ∪ 审计事件`
五侧证据做一次「可重放」自检。任一缺失即整笔退回（拨杆/单/槽/事件全不落），
单保持「写闪中」，绝不出现「收口条已绿、跟随格却对不齐」。

冲突夹具「收口已绿、跟随格空、拨杆已拧」下的冻结证据臂结论：
**退回收口那笔**（把收口绿退回），而不是让绿回执压住空跟随格。
（对照臂「回退跟随缺口账」会允许收口条暂留、另钉缺口——两臂在回归里结论相反，
本模块只实现前者，保持单一真源自洽。）

本模块只负责回退档跟随与收口证据；硬退与切槽抢点另题。
"""
from __future__ import annotations

import sqlite3

# 拨杆只有两档。任何其他值（例如被「收口成功条」顺手写进来的「跟现档」）都是脏档，
# 不得被当成现档参与跟随或收口。
VALID_MODES = ("失败硬退", "挂缺口可核")


def read_policy(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT mode, hold_sec, version FROM rollback_policy WHERE id=1"
    ).fetchone()
    return {"mode": row["mode"], "hold_sec": row["hold_sec"], "version": row["version"]}


def _record_follow(
    conn: sqlite3.Connection,
    flip_id: int | None,
    order_id: int,
    from_mode: str | None,
    to_mode: str,
    outcome: str,
    at: str,
) -> None:
    """落一条跟随痕。测试会替换此函数以模拟「半截脏跟随」，验证整笔回滚。"""
    conn.execute(
        """
        INSERT INTO policy_follows(flip_id, order_id, from_mode, to_mode, outcome, at)
        VALUES (?,?,?,?,?,?)
        """,
        (flip_id, order_id, from_mode, to_mode, outcome, at),
    )


def in_flight_orders(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    # 拧档同步只认单据本身：不依赖 boards 联接，孤儿单也不得漏跟。
    return conn.execute(
        """
        SELECT id, policy_mode, policy_hold_sec, policy_version
        FROM flash_orders
        WHERE status = '写闪中'
        ORDER BY id
        """
    ).fetchall()


def apply_flip(conn: sqlite3.Connection, new_mode: str, new_hold_sec: int, at: str) -> dict:
    """拧档：改真源 + 记流水 + 同笔同步所有在途单并落跟随痕。调用方须已开写事务。

    返回 {changed, flip_id, affected, policy}。档位与 hold 都没变时不升版本、不落流水。
    """
    old = read_policy(conn)
    if old["mode"] == new_mode and int(old["hold_sec"]) == int(new_hold_sec):
        return {"changed": False, "flip_id": None, "affected": 0, "policy": old}

    new_version = int(old["version"]) + 1
    conn.execute(
        "UPDATE rollback_policy SET mode=?, hold_sec=?, version=? WHERE id=1",
        (new_mode, new_hold_sec, new_version),
    )
    cur = conn.execute(
        """
        INSERT INTO policy_flips(from_mode, to_mode, from_hold_sec, to_hold_sec,
                                 version_before, version_after, affected_orders, at)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        (old["mode"], new_mode, old["hold_sec"], new_hold_sec,
         old["version"], new_version, 0, at),
    )
    flip_id = cur.lastrowid

    inflight = in_flight_orders(conn)
    for o in inflight:
        conn.execute(
            "UPDATE flash_orders SET policy_mode=?, policy_hold_sec=?, policy_version=? WHERE id=?",
            (new_mode, new_hold_sec, new_version, o["id"]),
        )
        _record_follow(
            conn, flip_id, o["id"], o["policy_mode"] or old["mode"], new_mode, "跟随", at
        )
    conn.execute(
        "UPDATE policy_flips SET affected_orders=? WHERE id=?", (len(inflight), flip_id)
    )
    conn.execute(
        "INSERT INTO events(kind, ref, detail, at) VALUES (?,?,?,?)",
        ("回退拨", "policy",
         f"拧档 {old['mode']}→{new_mode} (v{old['version']}→v{new_version})，随单 {len(inflight)}",
         at),
    )
    return {
        "changed": True,
        "flip_id": flip_id,
        "affected": len(inflight),
        "policy": {"mode": new_mode, "hold_sec": new_hold_sec, "version": new_version},
    }


def repair_lever_if_dirty(conn: sqlite3.Connection, at: str) -> dict | None:
    """历史库可能被旧「收口成功条」顺手写成非法档（如「跟现档」）。

    这里只在真源非法时按拧档流水回推一次，并**落审计事件**（不静默），
    让现档模式重新落在两档之内、且由最新流水背书。

    同时把**在途单**上残留的同一非法档一并收束到修复后的档（只动在途单；
    已收口单的冻结戳只读，绝不回写，其证据缺口在校验屏「撤回」列如实示人）。
    """
    pol = read_policy(conn)
    if pol["mode"] in VALID_MODES:
        return None
    versions = ledger_versions(conn)
    v = int(pol["version"])
    fixed_mode = versions.get(v) if v else None
    if fixed_mode not in VALID_MODES:
        # 退化到最新一笔流水的 to_mode，或默认档
        last = conn.execute(
            "SELECT to_mode FROM policy_flips ORDER BY id DESC LIMIT 1"
        ).fetchone()
        fixed_mode = last["to_mode"] if last and last["to_mode"] in VALID_MODES else VALID_MODES[0]
    conn.execute("UPDATE rollback_policy SET mode=? WHERE id=1", (fixed_mode,))
    conn.execute(
        "INSERT INTO events(kind, ref, detail, at) VALUES (?,?,?,?)",
        ("拨杆修复", "policy",
         f"现档 {pol['mode']} 非法，按流水回推为 {fixed_mode} (v{v})", at),
    )

    # 在途单上若也带着非法档，收束到 fixed_mode@v，并把它当作在此版本重新生根，
    # 记一条「拨杆修复」痕供重放（不伪装成一次正常拧档的「跟随」）。
    healed = []
    inflight = in_flight_orders(conn)
    bad_ids = []
    for o in inflight:
        if o["policy_mode"] not in VALID_MODES:
            bad_ids.append(o["id"])
    for oid in bad_ids:
        conn.execute(
            """
            UPDATE flash_orders
            SET policy_mode=?, policy_hold_sec=?, policy_version=?, policy_born_version=?
            WHERE id=?
            """,
            (fixed_mode, pol["hold_sec"], v, v, oid),
        )
        _record_follow(conn, None, oid, None, fixed_mode, "拨杆修复", at)
        healed.append(oid)
    if healed:
        conn.execute(
            "INSERT INTO events(kind, ref, detail, at) VALUES (?,?,?,?)",
            ("拨杆修复", "orders",
             f"在途单 {healed} 收束至 {fixed_mode}@v{v}", at),
        )
    return {"from": pol["mode"], "to": fixed_mode, "version": v, "healed_orders": healed}


# ---------------------------------------------------------------------------
# 证据重放：收口成功条必须能被这五侧证据复核，而不是只染个绿。
# ---------------------------------------------------------------------------

def ledger_versions(conn: sqlite3.Connection) -> dict[int, str]:
    """version_after -> to_mode。拧档流水才是版本变更的唯一背书。"""
    rows = conn.execute(
        "SELECT version_after, to_mode FROM policy_flips ORDER BY id"
    ).fetchall()
    return {int(r["version_after"]): r["to_mode"] for r in rows}


def lever_gaps(conn: sqlite3.Connection) -> list[dict]:
    """拨杆真源自身是否自洽：模式合法、非零版本有流水背书。"""
    pol = read_policy(conn)
    versions = ledger_versions(conn)
    gaps: list[dict] = []
    if pol["mode"] not in VALID_MODES:
        gaps.append({"侧": "拨杆", "缺口": f"现档模式非法：{pol['mode']}"})
    v = int(pol["version"])
    if v > 0:
        if v not in versions:
            gaps.append({"侧": "拧档流水", "缺口": f"现档 v{v} 无对应流水"})
        elif versions[v] != pol["mode"]:
            gaps.append({
                "侧": "拧档流水",
                "缺口": f"v{v} 流水记 {versions[v]}，现档却是 {pol['mode']}",
            })
    return gaps


def _stamp_gaps(row: sqlite3.Row, versions: dict[int, str]) -> list[dict]:
    """单内回退档（在途同步值或收口冻结戳）须为合法档位且有流水背书。"""
    gaps: list[dict] = []
    mode = row["policy_mode"]
    ver = int(row["policy_version"] or 0)
    if mode not in VALID_MODES:
        gaps.append({"侧": "单内冻结戳", "缺口": f"单内回退档非法：{mode}"})
        return gaps
    if ver > 0:
        if ver not in versions:
            gaps.append({"侧": "单内冻结戳", "缺口": f"单内 v{ver} 无流水背书"})
        elif versions[ver] != mode:
            gaps.append({
                "侧": "单内冻结戳",
                "缺口": f"单内 v{ver} 应为 {versions[ver]}，实为 {mode}",
            })
    return gaps


def _trace_gaps(conn: sqlite3.Connection, order_id: int) -> list[dict]:
    """每条跟随痕都要能对回拧档流水；对不上即为「无痕跟随」。"""
    gaps: list[dict] = []
    traces = conn.execute(
        "SELECT id, flip_id, to_mode FROM policy_follows WHERE order_id=? ORDER BY id",
        (order_id,),
    ).fetchall()
    for t in traces:
        if t["flip_id"] is None:
            # 收口同步等无流水痕：至少要落在合法档位上。
            if t["to_mode"] not in VALID_MODES:
                gaps.append({
                    "侧": "跟随痕",
                    "缺口": f"痕#{t['id']} 目标档非法：{t['to_mode']}",
                })
            continue
        f = conn.execute(
            "SELECT to_mode FROM policy_flips WHERE id=?", (t["flip_id"],)
        ).fetchone()
        if f is None:
            gaps.append({
                "侧": "跟随痕",
                "缺口": f"痕#{t['id']} 引用的流水#{t['flip_id']} 不存在",
            })
        elif f["to_mode"] != t["to_mode"]:
            gaps.append({
                "侧": "跟随痕",
                "缺口": f"痕#{t['id']} 目标档 {t['to_mode']} 与流水 {f['to_mode']} 不符",
            })
    return gaps


def _born_gaps(conn: sqlite3.Connection, row: sqlite3.Row) -> list[dict]:
    """单被拧到比开单更新的版本时，必须有一道能对上现档的跟随痕。

    这正是「界面已是新档、单内仍记开写时冻结戳、却无跟随痕」的脏跟随：
    只要 version 前进了而跟随格空，就记缺口、不得声称跟随已落。
    """
    born = int(row["policy_born_version"] or 0)
    ver = int(row["policy_version"] or 0)
    if ver <= born:
        return []
    hit = conn.execute(
        "SELECT 1 FROM policy_follows WHERE order_id=? AND to_mode=? AND outcome='跟随' LIMIT 1",
        (row["id"], row["policy_mode"]),
    ).fetchone()
    if hit is not None:
        return []
    return [{
        "侧": "跟随格",
        "缺口": (
            f"单由 v{born} 被改到 v{ver}({row['policy_mode']}) 却无对应跟随痕"
        ),
    }]


def _close_event_exists(conn: sqlite3.Connection, order_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM events WHERE kind='写闪收口' AND ref=? LIMIT 1",
        (f"order-{order_id}",),
    ).fetchone() is not None


def close_evidence_gaps(conn: sqlite3.Connection, order: sqlite3.Row) -> list[dict]:
    """收口前证据门：回执 ∪ 冻结戳 ∪ 跟随格 ∪ 拧档流水 须能重放。

    返回空列表才允许落冻结戳；否则调用方整笔退回（单保持写闪中）。
    特别地：在途单必须与现档同版——否则就是「界面已是新档、收口账仍记开写时
    冻结戳却无跟随痕」的脏跟随，必须在这里退回。
    """
    pol = read_policy(conn)
    gaps = lever_gaps(conn)
    versions = ledger_versions(conn)
    if order["policy_mode"] != pol["mode"] or int(order["policy_version"] or 0) != int(pol["version"]):
        gaps.append({
            "侧": "跟随格",
            "缺口": (
                f"在途单未同现档：单记 {order['policy_mode']}@v{order['policy_version']}，"
                f"现档 {pol['mode']}@v{pol['version']}"
            ),
        })
    gaps += _stamp_gaps(order, versions)
    gaps += _trace_gaps(conn, order["id"])
    gaps += _born_gaps(conn, order)
    return gaps


def received_evidence_gaps(
    conn: sqlite3.Connection, row: sqlite3.Row, versions: dict[int, str] | None = None
) -> list[dict]:
    """已收口单的「收口可核」重放：冻结戳、跟随痕、审计回执三方都要在。"""
    versions = ledger_versions(conn) if versions is None else versions
    gaps: list[dict] = []
    if not row["policy_frozen_at"]:
        gaps.append({"侧": "冻结戳", "缺口": "收口已声称成功却无冻结戳"})
    gaps += _stamp_gaps(row, versions)
    gaps += _trace_gaps(conn, row["id"])
    gaps += _born_gaps(conn, row)
    if not _close_event_exists(conn, row["id"]):
        gaps.append({"侧": "收口回执", "缺口": "缺写闪收口审计回执"})
    return gaps


def list_flips(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    flips = conn.execute(
        "SELECT * FROM policy_flips ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for f in flips:
        follows = conn.execute(
            "SELECT id, order_id, from_mode, to_mode, outcome, at FROM policy_follows WHERE flip_id=? ORDER BY id",
            (f["id"],),
        ).fetchall()
        item = dict(f)
        item["跟随"] = [dict(r) for r in follows]
        out.append(item)
    return out


def follow_view(conn: sqlite3.Connection) -> list[dict]:
    """校验屏跟随格：在途按现档、已收口按冻结节分列，附跟随痕与证据缺口供重放。

    跟随「已落」只在证据齐备时为真；缺口仍开时这只是投影，不得记成跟随已落。
    """
    pol = read_policy(conn)
    versions = ledger_versions(conn)
    lever = lever_gaps(conn)
    rows = conn.execute(
        """
        SELECT o.id, o.board_id, b.name AS board_name, o.target_slot, o.status,
               o.policy_mode, o.policy_hold_sec, o.policy_version, o.policy_frozen_at,
               o.policy_born_version, o.created_at
        FROM flash_orders o LEFT JOIN boards b ON b.id = o.board_id
        ORDER BY o.id DESC LIMIT 20
        """
    ).fetchall()
    out = []
    for r in rows:
        in_flight = r["status"] == "写闪中"
        traces = conn.execute(
            """
            SELECT id, flip_id, from_mode, to_mode, outcome, at
            FROM policy_follows WHERE order_id=? ORDER BY id
            """,
            (r["id"],),
        ).fetchall()
        if in_flight:
            synced = (
                r["policy_mode"] == pol["mode"]
                and int(r["policy_version"] or 0) == int(pol["version"])
                and not lever
            )
            gaps = list(lever) + _stamp_gaps(r, versions) + _trace_gaps(conn, r["id"]) + _born_gaps(conn, r)
            if not synced:
                gaps.append({
                    "侧": "跟随格",
                    "缺口": (
                        f"在途单未同现档：单记 {r['policy_mode']}@v{r['policy_version']}，"
                        f"现档 {pol['mode']}@v{pol['version']}"
                    ),
                })
            follow_state = "在途·跟现档" if synced else "在途·未同现档"
            close_ok: bool | None = None
            claim: str | None = None
            landed = bool(synced) and not gaps
        else:
            gaps = list(lever) + received_evidence_gaps(conn, r, versions)
            close_ok = not gaps
            follow_state = "已收口·冻结节" if close_ok else "已收口·证据缺口"
            claim = "成立" if close_ok else "撤回"
            landed = close_ok
        item = dict(r)
        item["跟随态"] = follow_state
        item["同现档"] = bool(synced) if in_flight else None
        item["收口可核"] = close_ok
        item["收口宣称"] = claim
        item["跟随已落"] = bool(landed)
        item["跟随缺口"] = [g["缺口"] for g in gaps]
        item["证据缺口"] = gaps
        item["跟随痕"] = [dict(t) for t in traces]
        out.append(item)
    return out

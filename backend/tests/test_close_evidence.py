"""收口证据臂回归：收口成功条不得与回退拨跟随格证据拧开。

冲突夹具「收口已绿、跟随格空、拨杆已拧」下本臂结论固定为：
**冻结证据臂——把收口绿退回**（收口那笔 409，单保持写闪中），
而不是让绿回执压住空跟随格。回归路径：
  1) 收口绿跟随空
  2) 新档偷改无痕
  3) 连拧两档跟随乱
  4) 拧拨与收口交错
"""
from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_path = tmp_path / "slotflash.db"
    monkeypatch.setenv("SLOTFLASH_DB", str(db_path))

    import app.config
    import app.db
    import app.seed
    import app.services.policy
    import app.routers.policy
    import app.routers.orders
    import app.routers.align
    import app.routers.settings
    import app.routers.slots
    import app.main

    for m in (app.config, app.db, app.seed, app.services.policy,
              app.routers.policy, app.routers.orders, app.routers.align,
              app.routers.settings, app.routers.slots, app.main):
        importlib.reload(m)

    client = TestClient(app.main.app)
    yield client


def _new_order(client, slot="B", board=1, fw=1):
    r = client.post("/api/写闪单", json={"board_id": board, "target_slot": slot, "firmware_id": fw})
    assert r.status_code == 200, r.text
    return r.json()


def _flip(client, mode, hold=20):
    r = client.post("/api/回退拨", json={"mode": mode, "hold_sec": hold})
    assert r.status_code == 200, r.text
    return r.json()


def _follow_row(client, oid):
    return {r["id"]: r for r in client.get("/api/回退拨/跟随").json()}[oid]


def _close(client, oid):
    return client.post(f"/api/写闪单/{oid}/收口")


def test_conflict_fixture_close_green_grid_empty_lever_flipped(env):
    """冲突夹具：收口已绿、跟随格空、拨杆已拧 → 冻结证据臂退回收口绿。

    构造：开单后把单内档偷偷改成旧值（模拟「界面已新档、单内仍是旧戳」），
    再拧一次档。此时单与现档对不齐、跟随格缺口开着——收口必须被退回。
    """
    o = _new_order(env)
    _flip(env, "挂缺口可核", 35)  # 拨杆已拧，单随之跟随并留痕（正常）

    # 人为抹掉跟随痕并回退单内档，制造「跟随格空、拨杆已拧」的半截拧拨。
    import app.db as dbmod
    with dbmod.write_tx() as conn:
        conn.execute("DELETE FROM policy_follows WHERE order_id=?", (o["id"],))
        conn.execute(
            "UPDATE flash_orders SET policy_mode='失败硬退', policy_version=0 WHERE id=?",
            (o["id"],),
        )

    grid = _follow_row(env, o["id"])
    assert grid["status"] == "写闪中"
    assert grid["跟随已落"] is False
    assert grid["跟随缺口"], grid

    r = _close(env, o["id"])
    assert r.status_code == 409, r.text
    body = r.json()["detail"]
    assert body["错误"] == "收口证据缺口，收口退回"
    assert body["证据缺口"]

    # 收口那笔整体不落：单仍写闪中、无冻结戳、无收口审计回执。
    row = [x for x in env.get("/api/写闪单").json() if x["id"] == o["id"]][0]
    assert row["status"] == "写闪中"
    assert row["policy_frozen_at"] is None
    ev = [e for e in env.get("/api/事件").json() if e["kind"] == "写闪收口" and e["ref"] == f"order-{o['id']}"]
    assert ev == []


def test_close_green_with_empty_follow_is_returned(env):
    """路径 1：收口绿、跟随空。证据门必须在落冻结戳前拦住。"""
    o = _new_order(env)
    # 开单后拧档，正常应留痕；删除痕制造「有版本前进、无跟随痕」。
    _flip(env, "挂缺口可核", 35)
    import app.db as dbmod
    with dbmod.write_tx() as conn:
        conn.execute("DELETE FROM policy_follows WHERE order_id=?", (o["id"],))

    r = _close(env, o["id"])
    assert r.status_code == 409, r.text
    grid = _follow_row(env, o["id"])
    assert grid["跟随已落"] is False
    assert grid["status"] == "写闪中"


def test_new_version_silently_rewritten_without_trace_is_caught(env):
    """路径 2：新档偷改无痕。单被改到新版本却没有跟随痕 → 收口退回。"""
    o = _new_order(env)
    import app.db as dbmod
    # 直接把单内档改成现档 v1 的样子，但既不拧拨杆也不落痕（偷改）。
    with dbmod.write_tx() as conn:
        conn.execute(
            "UPDATE flash_orders SET policy_mode='挂缺口可核', policy_version=1 WHERE id=?",
            (o["id"],),
        )
    # 现档仍然是 v0/失败硬退：单与现档不一致 → 收口必退。
    grid = _follow_row(env, o["id"])
    assert grid["跟随已落"] is False
    r = _close(env, o["id"])
    assert r.status_code == 409


def test_double_flip_then_close_is_verifiable(env):
    """路径 3：连拧两档跟随乱。两次拧档各留一痕，收口须能重放且可核。"""
    o = _new_order(env)
    _flip(env, "挂缺口可核", 35)
    _flip(env, "失败硬退", 20)

    grid = _follow_row(env, o["id"])
    follows = [t for t in grid["跟随痕"] if t["outcome"] == "跟随"]
    assert [t["to_mode"] for t in follows] == ["挂缺口可核", "失败硬退"]
    assert grid["跟随已落"] is True
    assert grid["跟随缺口"] == []

    r = _close(env, o["id"])
    assert r.status_code == 200, r.text
    closed = r.json()
    assert closed["status"] == "已完成"
    assert closed["policy_frozen_at"] is not None
    grid = _follow_row(env, o["id"])
    assert grid["跟随态"] == "已收口·冻结节"
    assert grid["收口可核"] is True
    assert grid["收口宣称"] == "成立"
    assert grid["跟随已落"] is True


def test_interleaved_flip_and_close_settles_one_way(env):
    """路径 4：拧拨与收口交错。最终要么可核收口、要么在途跟现档，不得半截。"""
    o = _new_order(env)
    _flip(env, "挂缺口可核", 35)
    r = _close(env, o["id"])
    assert r.status_code == 200, r.text
    # 收口后再拧：已收口单不得被改写，冻结节只读。
    _flip(env, "失败硬退", 20)

    row = [x for x in env.get("/api/写闪单").json() if x["id"] == o["id"]][0]
    assert row["status"] == "已完成"
    assert row["policy_mode"] == "挂缺口可核"  # 冻结节未被事后拧档改写
    grid = _follow_row(env, o["id"])
    assert grid["跟随态"] == "已收口·冻结节"
    assert grid["收口可核"] is True


def test_align_snapshot_exposes_withdrawn_close(env):
    """校验屏必须把撤回收口摆到明面，而不是只给绿。"""
    o = _new_order(env)
    _flip(env, "挂缺口可核", 35)
    assert _close(env, o["id"]).status_code == 200
    # 抹掉收口审计回执，制造「收口已绿、回执却缺」的证据缺口。
    import app.db as dbmod
    with dbmod.write_tx() as conn:
        conn.execute("DELETE FROM events WHERE kind='写闪收口' AND ref=?", (f"order-{o['id']}",))
    snap = env.get("/api/校验").json()
    assert snap["收口证据"]["可核"] is False
    assert o["id"] in snap["收口证据"]["撤回单"]
    grid = [r for r in snap["跟随格"] if r["id"] == o["id"]][0]
    assert grid["跟随已落"] is False
    assert grid["收口宣称"] == "撤回"
    assert grid["跟随缺口"]


def test_corrupted_lever_mode_is_repaired_on_next_flip(env):
    """旧「收口成功条」曾把现档写成非法「跟现档」；下一次拧档须按流水回推。"""
    import app.db as dbmod
    _flip(env, "挂缺口可核", 35)  # 造一笔流水 v1 -> 挂缺口可核
    with dbmod.write_tx() as conn:
        conn.execute("UPDATE rollback_policy SET mode='跟现档' WHERE id=1")

    gaps = env.get("/api/校验").json()["收口证据"]["拨杆缺口"]
    assert gaps  # 校验屏当场看得见非法现档

    res = _flip(env, "失败硬退", 20)
    rep = res["拨杆修复"]
    assert rep["from"] == "跟现档"
    assert rep["to"] == "挂缺口可核"
    assert rep["version"] == 1
    assert res["policy"]["mode"] == "失败硬退"
    assert res["policy"]["version"] == 2


def test_corrupted_inflight_order_is_healed_on_flip(env):
    """在途单也带着非法档时，拧档须把它收束到合法档并留修复痕，之后能正常收口。"""
    import app.db as dbmod
    o = _new_order(env)
    with dbmod.write_tx() as conn:
        # 模拟旧脏库：拨杆与在途单都被写成非法「跟现档」。
        conn.execute("UPDATE rollback_policy SET mode='跟现档' WHERE id=1")
        conn.execute(
            "UPDATE flash_orders SET policy_mode='跟现档', policy_version=0 WHERE id=?",
            (o["id"],),
        )

    res = _flip(env, "挂缺口可核", 35)
    assert res["拨杆修复"]["healed_orders"] == [o["id"]]
    grid = _follow_row(env, o["id"])
    assert grid["policy_mode"] == "挂缺口可核"
    assert grid["跟随已落"] is True
    # 修复后可核收口。
    assert _close(env, o["id"]).status_code == 200


def test_orphan_inflight_close_does_not_crash(env):
    """孤儿单（板不存在）收口前置仍应以证据为准，不因缺板而误绿。"""
    import app.db as dbmod
    conn = dbmod.connect()
    conn.isolation_level = None
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN IMMEDIATE")
    cur = conn.execute(
        """INSERT INTO flash_orders(board_id, target_slot, firmware_id, status, note, created_at,
                                    policy_mode, policy_hold_sec, policy_version, policy_born_version)
           VALUES (99,'B',1,'写闪中','孤儿单','2026-01-01T00:00:00Z','失败硬退',20,0,0)"""
    )
    oid = cur.lastrowid
    conn.execute("COMMIT")
    conn.close()

    # 无目标槽（board 99 无槽位）→ 收口 409（槽前置）。
    r = _close(env, oid)
    assert r.status_code == 409

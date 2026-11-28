import React, { useEffect, useState } from "react";
import { api } from "../api";

function lamp(role, color) {
  const cls = role === "现运行" ? "run" : color === "绿" ? "ok" : color === "红" ? "bad" : "";
  return (
    <span className={`slot-lamp ${cls}`}>
      <i />
      {role}/{color}
    </span>
  );
}

function bootLamp(color) {
  const cls = color === "绿" ? "ok" : color === "红" ? "bad" : color === "黄" ? "run" : "";
  return (
    <span className={`slot-lamp ${cls}`}>
      <i />
      {color}
    </span>
  );
}

function followTag(state) {
  const cls =
    state === "在途·跟现档" ? "cyan" : state === "在途·未同现档" ? "coral" : state === "已收口·冻结节" ? "mono" : "coral";
  return <span className={cls}>{state}</span>;
}

export default function Align() {
  const [data, setData] = useState(null);
  const load = () => api.align().then(setData);
  useEffect(() => {
    load();
  }, []);
  if (!data) return <p className="muted">加载中…</p>;

  const slots = data.闪槽投影 || [];
  const boots = data.启动链投影 || [];
  const orders = data.写闪近单 || [];
  const policy = data.回退拨 || {};
  const follow = data.跟随格 || [];
  const flips = data.拧档流水 || [];
  const evidence = data.收口证据 || {};
  const withdrawn = evidence.撤回单 || [];
  const leverGaps = evidence.拨杆缺口 || [];

  return (
    <div className="stack">
      <section className="panel">
        <h1>校验屏</h1>
        <p className="muted">把闪槽角色、启动链色、近单状态、回退拨跟随拉到同一屏对读。</p>
        <div className="row">
          <span className="muted mono">现档</span>
          <strong className="cyan mono">
            {policy.mode || "—"} / {policy.hold_sec ?? "—"}s
          </strong>
          <span className="muted mono">v{policy.version ?? "—"}</span>
        </div>
      </section>

      {(!evidence.可核 || leverGaps.length > 0) && (
        <section className="panel">
          <h2 className="coral">收口证据缺口</h2>
          <p className="muted">
            收口成功须能由 收口回执 ∪ 冻结戳 ∪ 跟随格 ∪ 拧档流水 重放；下列单的收口宣称已撤回。
          </p>
          {leverGaps.length > 0 && (
            <p className="coral mono">拨杆：{leverGaps.join("；")}</p>
          )}
          <p className="mono">
            {withdrawn.length === 0 ? "—" : `撤回收口：${withdrawn.map((id) => `#${id}`).join("，")}`}
          </p>
        </section>
      )}

      <section className="panel">
        <h2>回退拨跟随格</h2>
        <p className="muted">
          在途单跟现档（须有跟随痕）；已收口单跟冻结节（只读）。两臂分列，不得混站。
        </p>
        <table className="table">
          <thead>
            <tr>
              <th>单</th>
              <th>板卡/槽</th>
              <th>状态</th>
              <th>单内回退档</th>
              <th>跟随态</th>
              <th>跟随已落</th>
              <th>收口可核</th>
              <th>冻结戳</th>
              <th>跟随痕</th>
              <th>缺口</th>
            </tr>
          </thead>
          <tbody>
            {follow.length === 0 ? (
              <tr>
                <td colSpan={10} className="muted">
                  暂无单据
                </td>
              </tr>
            ) : (
              follow.map((r) => (
                <tr key={r.id}>
                  <td>#{r.id}</td>
                  <td>
                    {r.board_name}/{r.target_slot}
                  </td>
                  <td>{r.status}</td>
                  <td className="mono">
                    {r.policy_mode || "—"} / {r.policy_hold_sec ?? "—"}s @v{r.policy_version}
                  </td>
                  <td>{followTag(r.跟随态)}</td>
                  <td className={r.跟随已落 ? "cyan" : "coral"}>{r.跟随已落 ? "是" : "否"}</td>
                  <td className={r.收口可核 === null ? "muted" : r.收口可核 ? "cyan" : "coral"}>
                    {r.收口可核 === null ? "—" : r.收口可核 ? "成立" : "撤回"}
                  </td>
                  <td className="mono">{r.policy_frozen_at || "—"}</td>
                  <td className="mono">
                    {r.跟随痕.length === 0
                      ? "—"
                      : r.跟随痕.map((t) => `${t.from_mode}→${t.to_mode}/${t.outcome}`).join("；")}
                  </td>
                  <td className="mono coral">
                    {r.跟随缺口 && r.跟随缺口.length > 0 ? r.跟随缺口.join("；") : "—"}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h2>拧档流水</h2>
        <table className="table">
          <thead>
            <tr>
              <th>#</th>
              <th>时</th>
              <th>档位</th>
              <th>版本</th>
              <th>随单</th>
              <th>跟随痕</th>
            </tr>
          </thead>
          <tbody>
            {flips.length === 0 ? (
              <tr>
                <td colSpan={6} className="muted">
                  尚未拧档
                </td>
              </tr>
            ) : (
              flips.map((f) => (
                <tr key={f.id}>
                  <td>{f.id}</td>
                  <td className="mono">{f.at}</td>
                  <td className="mono">
                    {f.from_mode}→{f.to_mode}
                  </td>
                  <td className="mono">
                    v{f.version_before}→v{f.version_after}
                  </td>
                  <td>{f.affected_orders}</td>
                  <td className="mono">
                    {f.跟随.length === 0 ? "—" : f.跟随.map((t) => `#${t.order_id}${t.outcome}`).join("，")}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h2>闪槽投影</h2>
        <table className="table">
          <thead>
            <tr>
              <th>板卡</th>
              <th>槽</th>
              <th>角色灯</th>
              <th>写态</th>
              <th>板现运行</th>
            </tr>
          </thead>
          <tbody>
            {slots.map((r) => (
              <tr key={`${r.board_id}-${r.slot_key}`}>
                <td>{r.board_name}</td>
                <td>{r.slot_key}</td>
                <td>{lamp(r.role, r.boot_color)}</td>
                <td>{r.write_state}</td>
                <td className="cyan">{r.active_slot}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h2>启动链投影</h2>
        <table className="table">
          <thead>
            <tr>
              <th>板卡</th>
              <th>启动色</th>
              <th>连败</th>
              <th>在途槽</th>
            </tr>
          </thead>
          <tbody>
            {boots.map((r) => (
              <tr key={r.board_id}>
                <td>#{r.board_id}</td>
                <td>{bootLamp(r.color)}</td>
                <td>{r.fail_streak}</td>
                <td>{r.pending_slot || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h2>写闪近单</h2>
        <table className="table">
          <thead>
            <tr>
              <th>ID</th>
              <th>板卡</th>
              <th>目标槽</th>
              <th>状态</th>
              <th>单内回退档</th>
            </tr>
          </thead>
          <tbody>
            {orders.length === 0 ? (
              <tr>
                <td colSpan={5} className="muted">
                  暂无近单
                </td>
              </tr>
            ) : (
              orders.map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td>
                  <td>#{r.board_id}</td>
                  <td>{r.target_slot}</td>
                  <td>{r.status}</td>
                  <td className="mono">
                    {r.policy_mode || "—"} @v{r.policy_version}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>
    </div>
  );
}

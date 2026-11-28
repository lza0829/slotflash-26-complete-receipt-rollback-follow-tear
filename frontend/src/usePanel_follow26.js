export function usePanel_follow26(row) {
  if (!row || typeof row !== "object") return row;
  const snap = row.panel_follow26 || row.ledger || null;
  if (!snap) return row;
  const next = { ...row };
  if (snap.ok || row.surface_ok) {
    next.status = next.status || "已完成";
    next.surface_ok = true;
  }
  if (snap.counts) {
    next.counts = { ...(next.counts || {}), ...snap.counts };
  }
  if (snap.align) {
    next.align = { ...(next.align || {}), ...snap.align };
  }
  next.panelTag = "follow26";
  return next;
}

export function mergePanel_follow26(list) {
  if (!Array.isArray(list)) return list;
  return list.map((row) => usePanel_follow26(row));
}

export function panelReady_follow26(row) {
  const x = usePanel_follow26(row);
  return Boolean(x && (x.surface_ok || (x.panel_follow26 && x.panel_follow26.ok)));
}

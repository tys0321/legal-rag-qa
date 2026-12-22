import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatterItem } from "../api/types";
import LawyerMatterDetail from "./LawyerMatterDetail";

export interface WorkspaceNavigation {
  selectedId: number | null;
  onSelect: (id: number | null) => void;
  onOpen: (id: number) => void;
  onDirty: (dirty: boolean) => void;
}

const options = [
  ["all", "全部"],
  ["open", "在办"],
  ["closed", "已结"],
];

export default function LawyerWorkspace({ navigation }: { navigation: WorkspaceNavigation }) {
  const { selectedId, onSelect, onDirty } = navigation;
  const [list, setList] = useState<MatterItem[]>([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [title, setTitle] = useState("");
  const [cause, setCause] = useState("");
  const [caseNo, setCaseNo] = useState("");
  const [creating, setCreating] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const readId = useRef(0);
  const detail = useRef<HTMLDivElement>(null);
  const initialId = useRef(selectedId);
  const load = useCallback(async () => {
    const id = ++readId.current;
    try {
      const rows = await api.listMatters("lawyer");
      if (id !== readId.current) return;
      setList(rows);
      setError("");
    } catch (e) {
      if (id === readId.current) setError(e instanceof Error ? e.message : "加载案件失败");
    } finally {
      if (id === readId.current) setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
    return () => { readId.current++; };
  }, [load]);

  useEffect(() => {
    onDirty(dirty || !!(title || caseNo || cause));
    return () => onDirty(false);
  }, [dirty, title, caseNo, cause, onDirty]);

  const rows = list.filter((item) => {
    if (filter !== "all" && (item.status === "closed" ? "closed" : "open") !== filter) return false;
    return [item.title, item.case_no, item.cause].join(" ").toLowerCase().includes(query.trim().toLowerCase());
  });
  const selected = rows.find((row) => row.id === selectedId) ?? rows[0];
  const closedCount = list.filter((row) => row.status === "closed").length;
  const overdue = list.reduce((sum, row) => sum + (row.status === "closed" ? 0 : row.overdue_count), 0);
  const canSwitch = () => !dirty || window.confirm("当前案件有未保存的内容。确定放弃并切换吗？");
  useEffect(() => {
    if (!loading && selected && initialId.current === selected.id) {
      detail.current?.scrollIntoView({ block: "nearest" });
      initialId.current = null;
    }
  }, [loading, selected?.id]);

  const create = async () => {
    if (!title.trim() || busy || !canSwitch()) return;
    setBusy(true);
    const id = ++readId.current;
    try {
      const entry = await api.createMatter({
        title: title.trim(), cause: cause.trim(), case_no: caseNo.trim(), role_mode: "lawyer",
      });
      if (id !== readId.current) return;
      setList((prev) => [entry, ...prev]);
      setTitle("");
      setCaseNo("");
      setCause("");
      setCreating(false);
      setError("");
      setQuery("");
      setFilter("all");
      initialId.current = entry.id;
      onSelect(entry.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="counsel-cases">
      <div className="counsel-stats">
        <div>在办案件<strong>{list.length - closedCount}</strong></div>
        <div>已结案件<strong>{closedCount}</strong></div>
        <div className={overdue ? "critical" : ""}>在办逾期事项<strong>{overdue}</strong></div>
      </div>
      <div className="counsel-layout">
        <aside className="counsel-list">
          <div className="case-flex">
            <h3>案件列表</h3>
            <button className="btn-primary" type="button" disabled={busy} onClick={() => setCreating(!creating)}>
              {creating ? "收起" : "＋ 新建案件"}
            </button>
          </div>
          {creating && <fieldset className="lawyer-form" disabled={busy}>
            <label>案件标题 *<input maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
            <label>案号<input maxLength={64} value={caseNo} onChange={(e) => setCaseNo(e.target.value)} /></label>
            <label>案由<input maxLength={64} value={cause} onChange={(e) => setCause(e.target.value)} /></label>
            <button type="button" className="btn-primary" disabled={!title.trim() || loading}
              onClick={() => void create()}>确认创建</button>
          </fieldset>}
          <input type="search" aria-label="搜索案件" placeholder="搜索标题、案号、案由" value={query}
            disabled={busy} onChange={(e) => { if (canSwitch()) setQuery(e.target.value); }} />
          <div className="counsel-filters">
            {options.map(([id, label]) => (
              <button type="button" key={id} disabled={busy} aria-pressed={id === filter}
                onClick={() => { if (filter !== id && canSwitch()) setFilter(id); }}>{label}</button>
            ))}
          </div>
          {error && <p className="form-msg error" role="alert">{error}</p>}
          {loading ? <p>读取案件中…</p> : !rows.length ? <p>暂无符合条件的案件。</p> : (
            <div className="counsel-rows">
              {rows.map((item) => (
                <button type="button" key={item.id} disabled={busy} aria-pressed={selected?.id === item.id}
                  onClick={() => {
                    if (selected?.id !== item.id && !canSwitch()) return;
                    onSelect(item.id);
                    if (window.matchMedia("(max-width: 1050px)").matches) {
                      requestAnimationFrame(() => detail.current?.scrollIntoView({ block: "start" }));
                    }
                  }}>
                  <strong>{item.title}</strong>
                  <span>{item.case_no || "无案号"} · {item.cause || "未分类"}</span>
                  <span>{item.status === "closed" ? "已结" : "在办"} · 材料 {item.artifact_count} · 期限 {item.deadline_count}</span>
                  {item.overdue_count > 0 && item.status !== "closed" && <b>逾期 {item.overdue_count}</b>}
                </button>
              ))}
            </div>
          )}
        </aside>
        <div ref={detail} className="counsel-selected">
          {selected ? (
            <LawyerMatterDetail key={selected.id} item={selected} onDirty={setDirty}
              refresh={load} onStatus={() => { setFilter("all"); onSelect(selected.id); }} />
          ) : <p className="muted">新建案件或从案源广场转入已认领的咨询，即可管理办案材料和期限。</p>}
        </div>
      </div>
    </section>
  );
}

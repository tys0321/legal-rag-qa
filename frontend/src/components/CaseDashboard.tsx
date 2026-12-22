import { useEffect, useState } from "react";
import type { MatterItem, UserMatterData } from "../api/types";
import { caseOverview, type OpenEntry } from "../utils/caseOverview";
import { ConsultIcon } from "./ConsultArt";
import "../styles/caseOverview.css";

interface Props {
  cases: MatterItem[];
  onOpen: (item: MatterItem) => void;
  onDone: (task: OpenEntry) => Promise<void>;
}

const filters = [["all", "全部"], ["open", "进行中"], ["closed", "已关闭"]];

export default function CaseDashboard({ cases, onOpen, onDone }: Props) {
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState("all");
  const [all, setAll] = useState(false);
  const [limit, setLimit] = useState(4);
  const [saving, setSaving] = useState(false);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const update = () => setNow(Date.now());
    const timer = window.setInterval(update, 60000);
    window.addEventListener("focus", update);
    return () => { clearInterval(timer); window.removeEventListener("focus", update); };
  }, []);
  const { tasks, today, overdue, upcoming, openCount, materialCount, ready } = caseOverview(cases, now);
  const display = all || !upcoming.length ? tasks : upcoming;
  const shown = cases.filter(row => (scope === "all" || row.status === scope) &&
    [row.title, row.cause, row.meta.summary].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const pct = materialCount ? Math.round(100 * ready / materialCount) : 0;
  return (
    <div className="case-overview">
      <section className="overview-totals" aria-label="进行中案件概况">
        <div><span>进行中案件</span><strong>{openCount}</strong></div>
        <div><span>待办事项</span><strong>{tasks.length}</strong></div>
        <div className={overdue ? "late" : ""}><span>已过计划日</span><strong>{overdue}</strong></div>
        <div className="overview-ready">
          <span>材料准备进度</span>
          <strong>{materialCount ? ready : "—"}{materialCount > 0 && <small> / {materialCount}</small>}</strong>
          <span className="overview-ring" aria-hidden="true"
            style={{ background: "conic-gradient(#7ae4cb " + pct + "%, #ffffff30 0)" }} />
        </div>
      </section>

      <section className="agenda">
        <div className="case-flex">
          <h3>{all || !upcoming.length ? "全部待办" : "近期待办"} <small>{display.length} 项</small></h3>
          {upcoming.length > 0 && upcoming.length !== tasks.length &&
            <button type="button" className="overview-link" onClick={() => { setAll(!all); setLimit(4); }}>
              {all ? "只看近期" : "全部待办（" + tasks.length + "）"}
            </button>}
        </div>
        <p>{tasks.length ? (all || !upcoming.length ? "按计划日期排列，未安排日期的待办放在最后。" :
          "包含已过计划日、今天及未来 7 天的安排。") + " 以北京时间为准。" : "进行中的案件暂无待办。"}</p>
        {display.slice(0, limit).map(task => {
          const { item, entry, index } = task;
          const date = entry.due_date;
          return (
            <div className="agenda-line" key={item.id + "-" + index}>
              <button type="button" disabled={saving} className="agenda-check"
                aria-label={"完成待办 " + entry.label} title="标记完成"
                onClick={async () => {
                  setSaving(true);
                  try { await onDone(task); } finally { setSaving(false); }
                }}>
                <svg width="14" height="14" aria-hidden="true" viewBox="0 0 14 14">
                  <path d="M2 7l3 3 7-7" stroke="currentColor" strokeWidth="1.6" fill="none" />
                </svg>
              </button>
              <button type="button" className="agenda-open" disabled={saving} onClick={() => onOpen(item)}>
                <span><strong>{entry.label}</strong><small>{item.title}</small></span>
                <span className={date && date < today ? "plan-past" : "plan-day"}>
                  {date === today ? "今天" : date || "日期待定"}
                </span>
                <ConsultIcon name="send" size={16} />
              </button>
            </div>
          );
        })}
        {display.length > limit && <button type="button" className="overview-link" onClick={() => setLimit(limit + 8)}>
          再看 {Math.min(8, display.length - limit)} 项</button>}
      </section>

      <div className="case-flex library-toolbar">
        <div className="library-tabs">
          {filters.map(([key, label]) => <button type="button" key={key} aria-pressed={scope === key}
            onClick={() => setScope(key)}>{label}</button>)}
        </div>
        <input type="search" aria-label="搜索我的案件" placeholder="搜索案件标题、类别或案情" value={query}
          onChange={e => setQuery(e.target.value)} />
      </div>
      {!shown.length && <p>没有符合条件的案件，请尝试其他关键词或分类。</p>}
      <div className="case-library">
        {shown.map(row => {
          const { materials = [], todos = [], summary } = row.meta as Partial<UserMatterData>;
          const closed = row.status === "closed";
          const n = materials.filter(m => m.done).length;
          const t = todos.filter(m => m.done).length;
          return (
            <button type="button" key={row.id} className="case-tile" disabled={saving} onClick={() => onOpen(row)}>
              <span className="case-flex">
                <span>{row.cause || "未分类"}</span>
                <span className={"status-pill " + (closed ? "st-closed" : "st-open")}>{closed ? "已关闭" : "进行中"}</span>
              </span>
              <strong>{row.title}</strong>
              <span className="case-excerpt">{summary || "待补充案情"}</span>
              <span className="case-flex">
                <span>材料 {n}/{materials.length} · 待办 {t}/{todos.length}</span>
                <time>{row.updated_at.slice(0, 10)}</time>
              </span>
              <progress value={n + t} max={materials.length + todos.length || 1} aria-label="材料与待办完成进度" />
            </button>
          );
        })}
      </div>
    </div>
  );
}

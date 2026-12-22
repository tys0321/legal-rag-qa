import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatterArtifact, MatterItem, UserMatterData } from "../api/types";
import { buildTimeline, type TimelineRow } from "../utils/timeline";
import "../styles/timeline.css";

interface Props {
  item: MatterItem;
  meta: UserMatterData;
  onUpdate: (item: MatterItem) => void;
  onDirty: (dirty: boolean) => void;
  suggestedTask?: string;
  showTasks?: boolean;
}

type Editor = { kind: "manual" | "task"; index: number; day: string; label: string; done?: boolean };
const filters = [
  ["all", "全部"], ["facts", "案情"], ["evidence", "材料"], ["task", "待办"],
] as const;
type Filter = typeof filters[number][0];

export default function CaseTimeline({ item, meta, onUpdate, onDirty, suggestedTask, showTasks }: Props) {
  const [files, setFiles] = useState<MatterArtifact[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [filter, setFilter] = useState<Filter>(suggestedTask || showTasks ? "task" : "all");
  const [fromReport, setFromReport] = useState(!!suggestedTask);
  const [editor, setEditor] = useState<Editor | null>(() => suggestedTask ?
    { kind: "task", day: "", label: suggestedTask, index: -1 } : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [limit, setLimit] = useState(40);
  const form = useRef<HTMLFormElement>(null);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const closed = item.status === "closed";
  const events = meta.events ?? [];
  const addingTask = filter === "task";
  useEffect(() => {
    let current = true;
    setLoading(true);
    setLoadError(false);
    api.listMatterArtifacts(item.id).then((entries) => {
      if (current) setFiles(entries.filter(e => e.kind === "evidence" && e.matter_id === item.id));
    }).catch(() => { if (current) setLoadError(true); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [item.id, attempt]);

  const rows = useMemo(() => buildTimeline(meta, files, item.id), [meta, files, item.id]);
  const visible = rows.filter(r => filter === "all" || (filter === "facts"
    ? r.kind === "manual" || r.kind === "summary" : filter === r.kind));
  const openEditor = (value: Editor | null) => {
    setFromReport(false);
    setEditor(value);
    setMessage("");
    setError("");
    onDirty(!!value);
    if (value) requestAnimationFrame(() => {
      form.current?.scrollIntoView({ block: "nearest" });
      form.current?.querySelector("textarea")?.focus({ preventScroll: true });
    });
  };
  const persist = async (patch: Partial<UserMatterData>, notice: string) => {
    if (busy || closed) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const saved = await api.updateMatter(item.id, { meta: patch });
      if (!active.current) return;
      onUpdate(saved);
      openEditor(null);
      setMessage(notice);
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败，请重试");
    } finally {
      setBusy(false);
    }
  };
  const save = () => {
    if (!editor || !editor.label.trim() || editor.label.trim().length > (editor.kind === "task" ? 200 : 300)) return;
    const { kind, index, day, label, done } = editor;
    if (kind === "task") {
      if (fromReport && meta.todos.some(t => t.label.trim() === label.trim() && !t.done)) {
        setError("清单里已有相同的待办，请修改内容或取消后更新原待办。");
        return;
      }
      const todos = [...meta.todos];
      todos[index < 0 ? todos.length : index] = { label: label.trim(), done: !!done, due_date: day || null };
      void persist({ todos }, "已更新案件待办。");
    } else if (day) {
      const next = [...events];
      next[index < 0 ? next.length : index] = { day, label: label.trim() };
      void persist({ events: next }, "事件已保存。");
    }
  };
  const renderEntry = (row: TimelineRow, index: number) => {
    const { kind, day, source, text, index: id, done } = row;
    const previous = visible[index - 1];
    const original = kind === "summary" ? meta.summary : kind === "evidence"
      ? files.find(file => file.id === id)?.payload.text : null;
    return (
      <li key={[kind, day, id, index].join("-")} className={"time-row time-" + kind}>
        <div className="time-day">
          {previous?.day !== day && (day ? <time dateTime={day}>{day}</time> : "日期待定")}
        </div>
        <div className="time-content">
          <span className="time-source">{kind === "evidence" && "材料 · "}{source}</span>
          <p>{text}</p>
          {typeof original === "string" && (
            <details><summary>核对原文</summary><p>{original}</p></details>
          )}
          {!closed && (kind === "manual" || kind === "task") && (
            <div className="time-buttons">
              <button type="button" disabled={!!editor || busy}
                onClick={() => openEditor({ kind, day, label: text, index: id, done })}>
                {kind === "manual" ? "编辑事件" : "更新待办"}
              </button>
              {kind === "manual" && <button type="button" disabled={!!editor || busy}
                onClick={() => {
                  if (window.confirm("删除这条手动记录？")) void persist({ events: events.filter((_, i) => i !== id) }, "事件已删除。");
                }}>删除事件</button>}
            </div>
          )}
        </div>
      </li>
    );
  };
  return (
    <section className="case-timeline">
      <div className="case-flex">
        <h2>案件时间线</h2>
        {!closed && <button className="btn-primary" type="button"
          disabled={!!editor || busy || (addingTask ? meta.todos.length >= 50 : events.length >= 100)}
          onClick={() => {
            if (filter === "evidence") setFilter("all");
            openEditor({ kind: addingTask ? "task" : "manual", index: -1, day: "", label: "" });
          }}>{addingTask ? "＋ 添加待办" : "＋ 添加事件"}</button>}
      </div>
      <p>按案情摘要与已保存摘录中出现的日期排列，请结合原文核对。待办日期由你设置，不推算法定期限。</p>
      {closed && <p>案件已关闭，重新开启后可编辑。</p>}
      {!addingTask && events.length >= 100 && <p>最多保存 100 条手动记录。</p>}
      {addingTask && meta.todos.length >= 50 && <p>最多保存 50 条待办。</p>}
      <div className="time-filters" aria-label="筛选时间线">
        {filters.map(([key, label]) =>
          <button type="button" key={key} aria-pressed={filter === key} disabled={!!editor || busy}
            onClick={() => { setFilter(key); setLimit(40); setMessage(""); }}>{label}</button>)}
      </div>
      {editor && <form ref={form} className="time-edit" onSubmit={e => { e.preventDefault(); save(); }}>
        {fromReport &&
          <p>内容来自 AI 报告，请核对后再保存。未保存前不会加入案件。</p>}
        <label>{editor.kind === "task" ? "待办内容" : "事件内容"}
          <textarea rows={3} value={editor.label} maxLength={fromReport ? undefined : editor.kind === "task" ? 200 : 300} required disabled={busy}
            placeholder={editor.kind === "task" ? "例如，核对到账金额" : "例如，收到工资明细"}
            onChange={e => setEditor({ ...editor, label: e.target.value })} />
        </label>
        {editor.kind === "task" && editor.label.trim().length > 200 &&
          <span className="form-msg error">请将建议整理为 200 字以内的一项待办。</span>}
        <label>{editor.kind === "task" ? "计划日期（可选）" : "事件日期"}
          <input type="date" min="0001-01-01" max="9999-12-31" value={editor.day} required={editor.kind === "manual"}
            disabled={busy} onChange={e => setEditor({ ...editor, day: e.target.value })} />
        </label>
        {editor.kind === "task" && <label><input type="checkbox" checked={!!editor.done} disabled={busy}
          onChange={e => setEditor({ ...editor, done: e.target.checked })} />已完成</label>}
        <div className="btn-row">
          <button type="submit" className="btn-primary" disabled={busy || !editor.label.trim() ||
            (editor.kind === "task" && editor.label.trim().length > 200) || (editor.kind === "manual" && !editor.day)}>
            {editor.kind === "task" ? "保存待办" : "保存事件"}
          </button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => openEditor(null)}>取消</button>
        </div>
      </form>}
      {error && <p role="alert" className="form-msg error">{error}</p>}
      {message && <p role="status" className="case-notice">{message}</p>}
      {loading && <p role="status">正在读取材料…</p>}
      {loadError && <p role="alert">材料加载失败，当前时间线不完整。
        <button type="button" className="btn-ghost" onClick={() => setAttempt(n => n + 1)}>重新加载</button>
      </p>}
      {!loading && !loadError && !visible.length && <p>暂无相关记录。可返回案件补充案情、待办和材料摘录。</p>}
      <ol>{visible.slice(0, limit).map(renderEntry)}</ol>
      {visible.length > limit && <button type="button" className="btn-ghost" onClick={() => setLimit(n => n + 40)}>
        显示更多（剩余 {visible.length - limit} 条）
      </button>}
    </section>
  );
}

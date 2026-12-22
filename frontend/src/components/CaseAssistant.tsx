import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { CaseGuidance, FollowUpQuestion, GuidanceItem, MatterItem, UserMatterData } from "../api/types";
import { ConsultIcon } from "./ConsultArt";

interface Props {
  item: MatterItem;
  onCheck: (key: "todos" | "materials", index: number) => void;
  onOpen: (tool: "timeline" | "opinion" | "evidence", reportId?: number) => void;
  onAdd: (text: string) => void;
}

const priorities = { overdue: "已过计划日", today: "今天", upcoming: "近期计划", normal: "待办" };
function label(row: GuidanceItem) {
  if (row.kind === "material") return "待备齐";
  if (row.kind === "evidence") return "摘录";
  return priorities[row.priority];
}

export default function CaseAssistant({ item, onCheck, onOpen, onAdd }: Props) {
  const [guide, setGuide] = useState<CaseGuidance | null>(null);
  const [next, setNext] = useState<FollowUpQuestion>();
  const [failure, setFailure] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    let active = true;
    setFailure(false);
    setGuide(null);
    setNext(undefined);
    api.getCaseFollowUp(item.id)
      .then(data => { if (active && !data.closed) setNext(data.questions[0]); })
      .catch(() => { /* 追问不可用时仍可打开分析页重试。 */ });
    api.getCaseGuidance(item.id)
      .then(data => { if (active) setGuide(data); })
      .catch(() => { if (active) setFailure(true); });
    return () => { active = false; };
  }, [item, attempt]);

  if (failure) return <p role="alert">案件助手暂时不可用，仍可使用下方工具。
    <button type="button" className="btn-ghost" onClick={() => setAttempt(n => n + 1)}>重试</button>
  </p>;
  if (!guide) return <p role="status">正在整理下一步…</p>;
  if (guide.closed) return null;
  const review = guide.report_review;
  const meta = item.meta as Partial<UserMatterData>;
  return (
    <section className="case-assistant">
      <div className="case-flex">
        <h3><ConsultIcon name="apply" size={20} /> 案件助手</h3>
        <span>待办 {guide.pending_todos} · 材料待备齐 {guide.missing_materials} · 摘录 {guide.evidence_count}</span>
      </div>
      {next && <div className="guide-next">
        <div>
          <span>{next.source === "report" ? "AI 报告追问" : next.source === "material" ? "材料核对" : "补充案情"}</span>
          <p>{next.prompt}</p>
        </div>
        <button type="button" className="btn-primary" onClick={() => onOpen("opinion")}>回答追问</button>
      </div>}
      {guide.items.length === 0 && <p>清单已处理完毕。可在时间线记录新进展。</p>}
      {guide.items.slice(0, expanded ? undefined : 2).map(row => {
        const key = row.kind === "todo" ? "todos" : "materials";
        const current = row.index == null ? undefined : meta[key]?.[row.index];
        return (
          <div className="guide-line" key={row.kind + "-" + row.index}>
            <div>
              <strong><span className={"guide-label plan-" + row.priority}>{label(row)}</span>{row.title}</strong>
              <p>{row.due_date && <time>{row.due_date} · </time>}{row.detail}</p>
            </div>
            {row.kind === "evidence" ?
              <button type="button" className="btn-ghost" onClick={() => onOpen("evidence")}>查看摘录</button> :
              <button type="button" className="btn-ghost"
                disabled={!current || current.done || current.label !== row.title ||
                  (current.due_date || null) !== (row.due_date || null)}
                onClick={() => { if (row.index != null) onCheck(key, row.index); }}>
                {row.kind === "todo" ? "标记完成" : "标记已备齐"}
              </button>}
          </div>
        );
      })}
      {guide.items.length > 2 && <button type="button" className="overview-link" aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}>{expanded ? "收起清单" : "查看全部 " + guide.items.length + " 项"}</button>}
      {review && <details className="guide-review">
        <summary>AI 报告建议 · 待你核对</summary>
        <p>{review.notice}</p>
        <h4>待核实事项</h4><p>{review.gaps}</p>
        <h4>建议行动</h4><p>{review.actions}</p>
        <div className="btn-row">
          <button type="button" className="btn-ghost" onClick={() => onAdd(review.actions)}>整理为待办</button>
          <button type="button" className="overview-link" onClick={() => onOpen("opinion", review.artifact_id)}>查看分析报告</button>
        </div>
      </details>}
      <div className="case-flex guide-note">
        <span>按已保存的清单整理，计划日由你设置。</span>
        <button type="button" className="overview-link" onClick={() => onOpen("timeline")}>安排待办日期 →</button>
      </div>
    </section>
  );
}

import { useEffect, useRef, useState, type RefObject } from "react";
import { api } from "../api/client";
import type { CaseAnalysis, MatterArtifact, UserMatterData } from "../api/types";
import { redact } from "../utils/redact";
import { composeAnalysis, isFollowUp } from "../utils/analysisPreview";
import { SourceDetail, SourceStatus } from "./SourceCard";
import CaseFollowUpCard from "./CaseFollowUpCard";
import "../styles/reportReader.css";

interface Props {
  caseId: number;
  meta: UserMatterData;
  entries: MatterArtifact[];
  save: (entry: MatterArtifact) => void;
  forget: (id: number) => void;
  onDirty: (value: boolean) => void;
  panelRef: RefObject<HTMLFieldSetElement>;
  removing: boolean;
  onLock: (value: boolean) => void;
}

function readAt(element?: HTMLElement | null, block: ScrollLogicalPosition = "start") {
  if (!element?.isConnected) return;
  element.focus({ preventScroll: true });
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  element.scrollIntoView({ block, behavior: reduced ? "instant" : "smooth" });
}

const reportSections = [
  ["facts", "用户陈述", "陈述"],
  ["gaps", "待核实事项", "待核实"],
  ["analysis", "初步分析", "分析"],
  ["actions", "下一步", "下一步"],
] as const;

export function CaseReport({ data }: { data: CaseAnalysis }) {
  const headings = useRef<Record<string, HTMLHeadingElement | null>>({});
  const sourceRefs = useRef<Array<HTMLDetailsElement | null>>([]);
  const [origin, setOrigin] = useState<{ index: number; button: HTMLButtonElement } | null>(null);
  // 保留旧报告中的引用编号，不能过滤掉无效项后重新排序。
  const sources = Array.isArray(data.sources) ? data.sources.map(source => {
    if (!source || typeof source !== "object") return null;
    const field = (value: unknown) => typeof value === "string" ? value : "";
    const title = field(source.title);
    const article = field(source.article);
    const text = field(source.text);
    if (!title && !article && !text) return null;
    return {
      title, article, text,
      effective_status: field(source.effective_status),
      effective_detail: field(source.effective_detail),
      effective_id: field(source.effective_id),
    };
  }) : [];
  const questions = Array.isArray(data.questions) ? data.questions.filter(q => typeof q === "string" && q.trim()) : [];
  return (
    <article className="case-report">
      <p>AI 分析仅供参考，不构成正式法律意见。请核对事实、条文与适用条件。</p>
      {["L1", "L2"].includes(data.risk_level) && <strong>存在较高风险，请咨询专业人士。</strong>}
      <nav className="report-nav" aria-label="报告段落">
        {reportSections.map(([key, title, short]) => <button key={key} type="button"
          aria-label={title} onClick={() => readAt(headings.current[key])}>{short}</button>)}
        <button type="button" aria-label="引用来源" onClick={() => readAt(headings.current.sources)}>来源</button>
      </nav>
      {reportSections.map(([key, title]) => (
        <section key={key}>
          <h4 ref={el => { headings.current[key] = el; }} tabIndex={-1}>{title}</h4>
          <p>{(typeof data[key] === "string" && data[key].trim() ? data[key] : "暂缺").split(/(\[\d+\])/g).map((part, index) => {
            if (index % 2 === 0) return part;
            const n = Number(part.slice(1, -1)) - 1;
            if (!sources[n]) return part + "（引用待核实）";
            return <button key={index} type="button" className="linkish" aria-label={`查看引用 ${n + 1}`}
              onClick={event => {
                const source = sourceRefs.current[n];
                if (source) {
                  setOrigin({ index: n, button: event.currentTarget });
                  source.open = true;
                  readAt(source.querySelector("summary"));
                }
              }}>{part}</button>;
          })}</p>
        </section>
      ))}
      {questions.length > 0 && <>
        <h4>这份报告提出的问题</h4>
        {questions.map((q, i) => <p key={i}>{i + 1}. {q}</p>)}
      </>}
      <h4 ref={el => { headings.current.sources = el; }} tabIndex={-1}>
        {sources.some(Boolean) ? "引用来源" : "本报告未附引用来源"}
      </h4>
      {sources.map((source, i) => source && (
        <details key={i} ref={(el) => { sourceRefs.current[i] = el; }}>
          <summary>[{i + 1}] {source.title || "未标明标题"} {source.article} <SourceStatus source={source} /></summary>
          {origin?.index === i && <button type="button" className="report-return" onClick={() => {
            readAt(origin.button, "center");
            setOrigin(null);
          }}>返回引用处</button>}
          <SourceDetail source={source} />
          <p>{source.text || "本条来源未附摘录正文。"}</p>
        </details>
      ))}
    </article>
  );
}

function toggled(ids: number[], id: number) {
  return ids.includes(id) ? ids.filter(n => n !== id) : [...ids, id];
}

export default function CaseAnalysisPanel({
  caseId, meta, entries, save, forget, onDirty, panelRef, onLock, removing,
}: Props) {
  const [selected, setSelected] = useState<number[]>([]);
  const [eventIndices, setEventIndices] = useState<number[]>([]);
  const [manual, setManual] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState<"analysis" | "delete" | null>(null);
  const [err, setErr] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const materials = entries.filter(item => item.kind === "evidence" && item.ref_record_id == null &&
    typeof item.payload.text === "string" && item.payload.text.trim());
  const answers = entries.filter(isFollowUp);
  const events = meta.events || [];
  const text = manual ?? composeAnalysis(caseId, meta, entries, selected, eventIndices);
  const tooLong = text.length > 12000;
  const dirty = writing || manual !== null || selected.length > 0 || eventIndices.length > 0;

  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  useEffect(() => onLock(writing || !!busy), [writing, busy, onLock]);
  useEffect(() => setConsent(false), [entries, writing]);

  const revise = (value: string) => {
    setManual(value);
    setConsent(false);
    setErr("");
  };
  const toggle = (id: number, event = false) => {
    if (manual !== null && !window.confirm("更改选择将重新整理预览，手动修改与脱敏内容会丢失。继续吗？")) return;
    if (event) setEventIndices(toggled(eventIndices, id));
    else setSelected(toggled(selected, id));
    setManual(null);
    setConsent(false);
    setErr("");
  };
  const deleteAnswer = async (id: number) => {
    const warning = manual === null ? "" : "发送预览将重新整理，手动修改和脱敏内容会丢失。";
    if (busy || writing || !window.confirm(`确定删除这条问答吗？删除后无法恢复，已有报告会保留。${warning}`)) return;
    setBusy("delete");
    setConsent(false);
    setDeleteError("");
    try {
      await api.deleteMatterArtifact(caseId, id);
      setSelected(ids => ids.filter(n => n !== id));
      setManual(null);
      forget(id);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : "删除失败，请稍后重试。");
    } finally {
      setBusy(null);
    }
  };
  const run = async () => {
    if (!consent || !text.trim() || tooLong || busy || writing) return;
    setBusy("analysis");
    setConsent(false);
    setErr("");
    try {
      const report = await api.analyzeMatter(caseId, { text, consent: true });
      setSelected([]);
      setEventIndices([]);
      setManual(null);
      save(report);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "生成失败，请稍后重试。");
    } finally {
      setBusy(null);
    }
  };
  return (
    <fieldset className="case-doc-form" disabled={!!busy || removing} ref={panelRef}>
      <CaseFollowUpCard caseId={caseId} entries={entries} onWrite={setWriting} save={save}
        selected={selected} onInclude={id => toggle(id)} />
      <h2>案件分析报告</h2>
      <p>默认只带入摘要和诉求。可勾选其他内容，核对全文后授权生成。每次分析都会保存一份新报告。</p>
      {answers.length > 0 && <>
        <h3>已保存的问答（{answers.length}）<small>勾选后加入分析</small></h3>
        <div className="followup-history">
          {answers.map(({ id, payload, created_at }) => (
            <div key={id}>
              <label><input type="checkbox" checked={selected.includes(id)} onChange={() => toggle(id)} />
                <span><strong>{payload.prompt}</strong>{payload.answer}</span>
              </label>
              <div className="case-flex">
                <time>{created_at.slice(0, 16).replace("T", " ")}</time>
                <button type="button" className="btn-ghost" disabled={writing}
                  onClick={() => void deleteAnswer(id)}>删除问答</button>
              </div>
            </div>
          ))}
        </div>
      </>}
      {deleteError && <p role="alert" className="form-msg error">{deleteError}</p>}
      {events.length > 0 && <>
        <h3>时间线事件（可选）</h3>
        <div className="analysis-options analysis-events">
          {events.map((event, i) => <label key={i}>
            <input type="checkbox" checked={eventIndices.includes(i)} onChange={() => toggle(i, true)} />
            {event.day} · {event.label}
          </label>)}
        </div>
      </>}
      {materials.length > 0 ? <>
        <h3>附加材料摘录（可选）</h3>
        <div className="analysis-options">
          {materials.map((entry) => (
            <label key={entry.id}><input type="checkbox" checked={selected.includes(entry.id)}
              onChange={() => toggle(entry.id)} />
              {entry.title} · {String(entry.payload.text || "").length} 字
            </label>
          ))}
        </div>
      </> : <p>本案还没有保存的摘录，可以返回案件添加材料。</p>}
      <div className="case-flex">
        <strong>本次发送全文（{text.length}/12000）</strong>
        <button className="btn-ghost" type="button" onClick={() => revise(redact(text))}>遮盖常见隐私信息</button>
      </div>
      <textarea aria-label="本次发送全文" rows={10} value={text} onChange={(e) => revise(e.target.value)} />
      <p>可直接修改上面文字，不会改动原档案。自动遮盖仅识别部分证件号、电话和邮箱，仍请检查姓名、住址等敏感信息。</p>
      {tooLong && <p role="alert" className="form-msg error">内容超过 12000 字，请删减文字或减少勾选的材料。</p>}
      {writing && <p role="status">本题回答尚未保存，请先保存或清空输入，再确认发送。</p>}
      <label className="analysis-consent">
        <input type="checkbox" disabled={writing} checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        我已核对全文，同意本次将以上文字发送给云端 AI 模型进行分析。
      </label>
      <button className="btn-primary" type="button" disabled={!consent || writing || tooLong || !text.trim() || !!busy} onClick={() => void run()}>
        {busy === "analysis" ? "正在生成报告，请稍候…" : "生成分析报告"}
      </button>
      {err && <p role="alert" className="form-msg error">报告生成未完成。{err} 重试前请重新确认授权。</p>}
    </fieldset>
  );
}

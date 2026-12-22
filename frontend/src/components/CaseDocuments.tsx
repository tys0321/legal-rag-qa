import { useEffect, useRef, useState } from "react";
import type { CaseAnalysis, LeadItem, MatterArtifact, MaterialPreview, UserMatterDraft } from "../api/types";
import { api } from "../api/client";
import { consultationText, redact } from "../utils/redact";
import CaseAnalysisPanel, { CaseReport } from "./CaseAnalysisPanel";
import ReportReview from "./ReportReview";
import { caseReports } from "../utils/reportReview";
import CaseMaterials, { MaterialData } from "./CaseMaterials";
import LeadPublishForm from "./LeadPublishForm";
import "../styles/caseDocuments.css";

export type CaseDocumentTab = "evidence" | "opinion" | "lawyer";

interface Props {
  tab: CaseDocumentTab;
  caseId: number;
  draft: UserMatterDraft;
  onDirty: (dirty: boolean) => void;
  reportId?: number;
}

export default function CaseDocuments({ tab, caseId, draft, onDirty, reportId }: Props) {
  const [entries, setEntries] = useState<MatterArtifact[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState(false);
  const [analysisLocked, setAnalysisLocked] = useState(false);
  const [newId, setNewId] = useState<number | null>(null);
  const [published, setPublished] = useState<LeadItem | null>(null);
  const alive = useRef(false);
  const archive = useRef<HTMLElement>(null);
  const questions = useRef<HTMLFieldSetElement>(null);
  const reportNodes = useRef(new Map<number, HTMLDetailsElement>());
  const readReport = (id: number) => {
    const report = reportNodes.current.get(id);
    if (!report) return false;
    report.open = true;
    report.querySelector("summary")?.focus({ preventScroll: true });
    report.scrollIntoView({ block: "start", behavior: "instant" });
    return true;
  };
  const { meta } = draft;
  useEffect(() => {
    let ignore = false;
    alive.current = true;
    if (tab !== "lawyer") {
      setLoading(true);
      setFailed(false);
      setError("");
      api.listMatterArtifacts(caseId).then((list) => {
        if (!ignore) setEntries(list.filter((item) => item.matter_id === caseId));
      }).catch((e) => {
        if (!ignore) {
          setFailed(true);
          setError(e instanceof Error ? e.message : "读取失败");
        }
      }).finally(() => { if (!ignore) setLoading(false); });
    }
    return () => { ignore = true; alive.current = false; };
  }, [caseId, tab, attempt]);
  useEffect(() => {
    if (newId) archive.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [newId]);
  useEffect(() => {
    if (failed || loading || !reportId || tab !== "opinion") return;
    if (!readReport(reportId)) {
      setError(prev => prev || "该报告已不可用，请返回案件刷新建议。");
    }
  }, [loading, reportId, tab]);
  const updateDirty = (value: boolean) => {
    if (alive.current) onDirty(value);
  };
  const save = (entry: MatterArtifact) => {
    if (entry.matter_id !== caseId) return;
    if (entry.kind !== "followup") setNewId(entry.id);
    setEntries((items) => [entry, ...items]);
  };
  const forget = (id: number) => {
    setEntries((items) => items.filter((item) => item.id !== id));
    if (id === newId) setNewId(null);
  };
  const remove = async (entry: MatterArtifact) => {
    const warning = tab === "evidence" ? "已生成的报告会保留。" : "材料摘录和已保存的问答会保留。";
    if (!window.confirm(`删除「${entry.title}」后无法恢复。${warning}确定删除吗？`)) return;
    setRemoving(true);
    try {
      await api.deleteMatterArtifact(caseId, entry.id);
      forget(entry.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败，请稍后重试");
    } finally {
      setRemoving(false);
    }
  };
  if (tab === "lawyer") {
    if (published) return (
      <div className="case-archive" role="status">
        <h2>已发布咨询</h2>
        <p>稍后可在「我的律师咨询」查看详情和进度。删除案件不会撤回已发布的咨询。</p>
        <h3>{published.title}</h3>
        <p>{published.scene} · {published.region} · {published.contact_masked}</p>
        <p className="case-extract-text">{published.summary}</p>
      </div>
    );
    return (
      <LeadPublishForm
        prefill={{ title: redact(draft.title), summary: redact(consultationText(meta.summary, meta.claims)) }}
        defaultScene={draft.cause}
        onDirty={onDirty}
        onPublished={setPublished}
      />
    );
  }
  const materials = entries.filter((item) => item.kind === "evidence" && typeof item.payload.text === "string");
  const visible = tab === "evidence" ? materials : caseReports(caseId, entries);
  const noun = tab === "evidence" ? "摘录" : "报告";
  if (loading) return <p role="status">正在读取案件记录…</p>;
  if (failed) return <div role="alert">暂时无法读取本案的{noun}。{error}
    <button type="button" className="btn-ghost" onClick={() => setAttempt(n => n + 1)}>重新读取</button>
  </div>;
  return (
    <>
      {error && <p role="alert" className="form-msg error">{error}</p>}
      {tab === "opinion" && <ReportReview reports={visible} onRead={readReport} />}
      {tab === "evidence"
        ? <CaseMaterials caseId={caseId} save={save} onDirty={updateDirty} />
        : <CaseAnalysisPanel caseId={caseId} meta={meta} entries={entries} save={save}
            onDirty={updateDirty} forget={forget} panelRef={questions} removing={removing}
            onLock={setAnalysisLocked} />}
      <section className="case-archive" ref={archive}>
        <h3>已保存的{noun}（{visible.length}）</h3>
        {newId && <p role="status" className="case-notice">{noun}已保存至「{draft.title}」。</p>}
        {tab === "opinion" && visible.length > 0 && <button type="button" className="btn-ghost followup-return"
          onClick={() => {
            const top = archive.current?.parentElement;
            top?.querySelector<HTMLButtonElement>(".report-tools button")?.focus({ preventScroll: true });
            top?.scrollIntoView({ block: "start", behavior: "instant" });
          }}>
          ↑ 返回追问与报告工具
        </button>}
        {!visible.length && !error && <p>本案暂无{noun}。</p>}
        {visible.map((item, index) => (
          <details key={item.id} ref={node => {
            if (node) reportNodes.current.set(item.id, node);
            else reportNodes.current.delete(item.id);
          }}
            open={newId === item.id ? true : undefined}>
            <summary>{item.title} {tab === "opinion" && visible.length > 1 && index === 0 && "· 最新"}
              <time>{item.created_at.slice(0, 16).replace("T", " ")}{tab === "opinion" && visible.length > 1 && " · #" + item.id}</time>
            </summary>
            {tab === "evidence" ? <>
              <MaterialData {...(item.payload as Partial<MaterialPreview>)} />
              <p className="case-extract-text">{String(item.payload.text)}</p>
            </> : <CaseReport data={item.payload as CaseAnalysis} />}
            <button className="btn-ghost" type="button" disabled={removing || analysisLocked} onClick={() => void remove(item)}>删除{noun}</button>
          </details>
        ))}
      </section>
    </>
  );
}

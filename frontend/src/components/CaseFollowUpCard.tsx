import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaseFollowUp, FollowUpQuestion, MatterArtifact } from "../api/types";
import { isFollowUp } from "../utils/analysisPreview";
import { ConsultIcon } from "./ConsultArt";
import "../styles/caseFollowUp.css";

interface Props {
  caseId: number;
  entries: MatterArtifact[];
  onWrite: (writing: boolean) => void;
  save: (entry: MatterArtifact) => void;
  onInclude: (id: number) => void;
  selected: number[];
}

const sourceLabels = { report: "最近一次 AI 报告", material: "材料清单", case: "案情核对" };
const isProgress = (q: FollowUpQuestion) => q.key.startsWith("progress:");

export default function CaseFollowUpCard({ caseId, entries, onWrite, save, onInclude, selected }: Props) {
  const [data, setData] = useState<CaseFollowUp | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [savedId, setSavedId] = useState<number | null>(null);
  const [outdated, setOutdated] = useState(false);
  const [previous, setPrevious] = useState<{ prompt: string; text: string }>();

  useEffect(() => {
    let active = true;
    setLoadFailed(false);
    setData(null);
    setIndex(0);
    setOutdated(false);
    setSavedId(id => entries[0]?.id === id ? id : null);
    api.getCaseFollowUp(caseId).then(result => {
      if (active) setData(result);
    }).catch(() => { if (active) setLoadFailed(true); });
    return () => { active = false; };
  }, [caseId, entries, retry]);

  const questions = data?.questions ?? [];
  const question = questions[index];
  const progressIndex = questions.findIndex(isProgress);
  const change = (value: string) => {
    setAnswer(value);
    onWrite(Boolean(value || previous));
    setError("");
    setSavedId(null);
  };
  const switchTo = (next: number) => {
    if (answer.trim() && !window.confirm("当前回答尚未保存，确定放弃并换题吗？")) return;
    change("");
    setIndex(next);
  };
  const submit = async () => {
    if (!answer.trim() || saving || outdated || !question) return;
    setSaving(true);
    setError("");
    try {
      const entry = await api.answerCaseFollowUp(caseId, { key: question.key, answer: answer.trim() });
      if (entry.matter_id !== caseId || !isFollowUp(entry) || entry.payload.key !== question.key) {
        throw new Error("未能核对保存结果，请返回案件重新查看。");
      }
      change("");
      setSavedId(entry.id);
      save(entry);
    } catch (e) {
      setError(e instanceof Error ? e.message : "回答保存失败，请稍后重试。");
      if (e instanceof ApiError && e.status === 409) setOutdated(true);
    } finally {
      setSaving(false);
    }
  };
  return (
    <section className="followup-card">
      <div className="case-flex">
        <h3><ConsultIcon name="chat" /> 案件追问</h3>
        {question && <span className="followup-source">
          {isProgress(question) ? "补充进展" : sourceLabels[question.source]} · {index + 1} / {questions.length}
        </span>}
      </div>
      {savedId && <div className="case-flex followup-notice">
        <span role="status">{selected.includes(savedId)
          ? "已加入下方预览，请在发送前核对全文。" : "回答已保存到本案，尚未加入分析。"}</span>
        {!selected.includes(savedId) && <button type="button" className="btn-ghost"
          onClick={() => onInclude(savedId)}>将这条回答加入分析</button>}
      </div>}
      {previous && <div className="followup-notice">
        <p>上一个问题已变化，已保留原回答。请先核对当前问题再使用。</p>
        <p>{previous.prompt}</p><p>{previous.text}</p>
        {question && !outdated && !answer && <button type="button" className="btn-ghost" onClick={() => {
          change(previous.text); setPrevious(undefined);
        }}>填入当前回答</button>}
        <button type="button" className="btn-ghost" onClick={() => {
          setPrevious(undefined); onWrite(Boolean(answer));
        }}>放弃原回答</button>
      </div>}
      {loadFailed ? <p role="alert">暂时无法读取追问，仍可在下方分析。
        <button type="button" className="btn-ghost" onClick={() => setRetry(n => n + 1)}>重试</button>
      </p> : !data ? <p role="status">正在整理本案问题…</p> :
        data.closed ? <p>案件已关闭，重新开启后可补充回答。</p> :
        question && <>
          <p className="followup-question" aria-live="polite">{question.prompt}</p>
          {question.source === "material" && <p>这项材料尚未勾选。请核实是否已有，回答不会改变清单。</p>}
          {question.source === "report" && <p>问题来自已有报告，请按实际情况核对。无需提供姓名、证件号或联系方式。</p>}
          <textarea aria-label="本题回答" disabled={saving || !!previous} readOnly={outdated} rows={3} maxLength={1500}
            placeholder={isProgress(question) ? "记录最近的进展或更正" : "写下你能确认的事实，暂不清楚可以换一题"} value={answer}
            onChange={event => change(event.target.value)} />
          <div className="case-flex">
            <span>保存时只写入本案，不发送给云端模型</span>
            <span>{answer.length}/1500</span>
          </div>
          <div className="btn-row">
            {outdated ? <button className="btn-ghost" type="button" onClick={() => {
              if (answer.trim()) setPrevious({ prompt: question.prompt, text: answer });
              setAnswer("");
              setError("");
              setRetry(n => n + 1);
            }}>刷新追问</button> : <>
              <button type="button" className="btn-primary" onClick={() => void submit()}
                disabled={saving || !answer.trim()}>{saving ? "保存中…" : "保存回答"}</button>
              {questions.length > 1 && <button type="button" className="btn-ghost" disabled={saving}
                onClick={() => switchTo((index + 1) % questions.length)}>换一题</button>}
              {progressIndex >= 0 && index !== progressIndex && <button type="button" disabled={saving}
                className="btn-ghost" onClick={() => switchTo(progressIndex)}>补充新进展</button>}
            </>}
          </div>
          {error && <p role="alert" className="form-msg error">{error}</p>}
        </>}
    </section>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatterArtifact, MatterDeadline, MatterItem } from "../api/types";
import MarkdownDoc from "./MarkdownDoc";
import ProDraftPanel from "./ProDraftPanel";

interface Props {
  item: MatterItem;
  onDirty: (value: boolean) => void;
  refresh: () => Promise<void>;
  onStatus: () => void;
}

const tabs = ["办案材料", "期限", "卷宗抽取", "意见书"] as const;
type Tab = typeof tabs[number];
const kindLabels: Record<string, string> = {
  note: "备注", evidence: "证据", extract: "卷宗", opinion: "意见书", contract: "合同",
  template: "文书", calculator: "计算", timeline: "时间线",
};

export default function LawyerMatterDetail({ item, onDirty, refresh, onStatus }: Props) {
  const id = item.id;
  const [tab, setTab] = useState<Tab>("办案材料");
  const [arts, setArts] = useState<MatterArtifact[]>([]);
  const [dates, setDates] = useState<MatterDeadline[]>([]);
  const [kind, setKind] = useState("note");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [label, setLabel] = useState("");
  const [day, setDay] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [consent, setConsent] = useState(false);
  const [seed, setSeed] = useState<Record<string, string>>();
  const [draftVersion, setDraftVersion] = useState(0);
  const [draftEdited, setDraftEdited] = useState(false);
  const [record, setRecord] = useState<{ id: number; markdown: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const active = useRef(false);
  const generation = useRef(0);
  const summary = typeof item.meta.lead_summary === "string" ? item.meta.lead_summary : "";
  const closed = item.status === "closed";
  const dirty = !!(title || body || label || day || excerpt || file || draftEdited);
  const read = useCallback(async () => {
    const request = ++generation.current;
    try {
      const [entries, deadlines] = await Promise.all([api.listMatterArtifacts(id), api.listMatterDeadlines(id)]);
      if (request !== generation.current) return;
      setArts(entries);
      setDates(deadlines);
    } catch (e) {
      setError(e instanceof Error ? e.message : "读取案件详情失败");
    }
  }, [id]);
  useEffect(() => {
    active.current = true;
    void read();
    return () => { active.current = false; generation.current++; };
  }, [read]);
  useEffect(() => {
    onDirty(dirty || busy);
    return () => onDirty(false);
  }, [dirty, busy, onDirty]);

  const run = async (operation: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await operation();
      if (active.current) await Promise.all([read(), refresh()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败");
    } finally {
      setBusy(false);
    }
  };

  const openDraft = (facts?: string) => {
    if (draftEdited && !window.confirm("当前意见书尚未保存。替换已有草稿吗？")) return;
    const [statement, demand] = (facts || "").split(/\n+我的诉求\n/);
    setSeed(facts ? { facts: statement.replace(/^案情摘要\n/, ""), goal: demand || "" } : undefined);
    setDraftVersion((v) => v + 1);
    setDraftEdited(false);
    setTab("意见书");
    setMessage("");
  };
  const openRecord = async (entry: MatterArtifact) => {
    if (!entry.ref_record_id || busy) return;
    setBusy(true);
    setError("");
    try {
      const data = await api.getRecord(entry.ref_record_id);
      setRecord({ id: entry.id, markdown: String(data.payload.markdown || data.summary) });
    } catch (e) {
      setError(e instanceof Error ? e.message : "无法打开草稿");
    } finally {
      setBusy(false);
    }
  };
  const extract = () => run(async () => {
    if (!consent) return;
    setConsent(false);
    if (file) await api.extractMatterUpload(id, file);
    else await api.extractMatterText(id, { text: excerpt, title: "卷宗要点抽取" });
    if (fileInput.current) fileInput.current.value = "";
    setFile(null);
    setExcerpt("");
    setTab("办案材料");
    setMessage("已保存卷宗处理结果，请核对提取内容。");
  });

  return (
    <>
      <div className="case-flex">
        <span className={`status-pill ${closed ? "st-closed" : "st-open"}`}>{closed ? "已结" : "在办"}</span>
        <div className="btn-row">
          <button type="button" className="btn-ghost" disabled={busy}
            onClick={() => void run(async () => {
              await api.updateMatter(id, { status: closed ? "open" : "closed" });
              if (active.current) onStatus();
            })}>{closed ? "重新开启" : "标记已结"}</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => {
            if (confirm(`确定删除「${item.title}」及其材料和期限？此操作不可恢复。`)) {
              void run(async () => { await api.deleteMatter(id); });
            }
          }}>删除案件</button>
        </div>
      </div>
      <h3 className="counsel-title">{item.title}</h3>
      <p className="muted">{item.case_no || "无案号"} · {item.cause || "未分类"} · {dates.filter((d) => !d.done).length} 项期限待处理</p>
      {summary && (
        <section className="counsel-summary">
          <h4>案源摘要</h4>
          <p>{summary}</p>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => openDraft(summary)}>
            用摘要预填意见书
          </button>
        </section>
      )}
      <div className="counsel-tabs">
        {tabs.map((name) => (
          <button key={name} type="button" aria-pressed={tab === name} disabled={busy}
            onClick={() => { setTab(name); setMessage(""); setError(""); }}>{name}</button>
        ))}
      </div>
      {error && <p role="alert" className="form-msg error">{error}</p>}
      {message && <p role="status" className="form-msg">{message}</p>}

      {tab === "办案材料" && <>
        <div className="counsel-archive">
          {!arts.length && <p className="muted">暂无办案材料，可以添加备注、证据摘录或处理卷宗。</p>}
          {arts.map((entry) => {
            const text = String(entry.payload.dossier_text || entry.payload.text || entry.payload.record_summary || "");
            return (
              <details key={entry.id}>
                <summary>{kindLabels[entry.kind] || "材料"} · {entry.title}<small>{entry.created_at.slice(0, 10)}</small></summary>
                <p>{text}</p>
                {record?.id === entry.id && <MarkdownDoc markdown={record.markdown} />}
                <div className="btn-row">
                  {entry.ref_record_id && <button type="button" className="btn-ghost" disabled={busy}
                    onClick={() => void openRecord(entry)}>查看原记录</button>}
                  {text && !entry.ref_record_id && <button type="button" className="btn-ghost" disabled={busy}
                    onClick={() => openDraft(text)}>用此材料预填意见书</button>}
                  <button type="button" className="btn-ghost" disabled={busy} onClick={() => {
                    if (confirm("从案件移除此项材料？移除后无法恢复。")) {
                      void run(async () => { await api.deleteMatterArtifact(id, entry.id); });
                    }
                  }}>移除材料</button>
                </div>
              </details>
            );
          })}
        </div>
        <fieldset className="lawyer-form" disabled={busy}>
          <label>添加材料
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="note">办案备注</option>
              <option value="evidence">证据摘录</option>
            </select>
          </label>
          <label>{kind === "note" ? "备注标题" : "证据标题"}
            <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="可选" />
          </label>
          <label>{kind === "note" ? "备注内容" : "证据内容"}
            <textarea rows={3} value={body} onChange={(e) => setBody(e.target.value)} />
          </label>
          <button type="button" className="btn-primary" disabled={body.trim().length < 2}
            onClick={() => void run(async () => {
              await api.addMatterArtifact(id, { kind, title: title.trim() || (kind === "note" ? "办案备注" : "证据摘录"),
                payload: { text: body.trim() } });
              setTitle(""); setBody(""); setMessage("已保存至本案。");
            })}>{kind === "note" ? "保存备注" : "保存证据摘录"}</button>
        </fieldset>
      </>}

      {tab === "期限" && <fieldset className="lawyer-form" disabled={busy}>
        {!dates.length && <p className="muted">暂无期限，添加后可勾选完成状态。</p>}
        {dates.map((d) => (
          <div className="case-flex" key={d.id}>
            <label className="check-row">
              <input type="checkbox" checked={d.done} onChange={() => void run(async () => {
                await api.updateMatterDeadline(id, d.id, { done: !d.done });
              })} />
              <span className={d.overdue && !d.done ? "deadline-overdue" : ""}>
                {d.label} · {d.due_date || "待定"}{d.overdue && !d.done && " · 已逾期"}
              </span>
            </label>
            <button className="btn-ghost" type="button" onClick={() => {
              if (confirm("确认删除这项期限？")) void run(async () => { await api.deleteMatterDeadline(id, d.id); });
            }}>删除期限</button>
          </div>
        ))}
        <label>期限名称<input maxLength={200} value={label} onChange={(e) => setLabel(e.target.value)} /></label>
        <label>截止日期<input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <button type="button" className="btn-primary" disabled={!label.trim()} onClick={() => void run(async () => {
          await api.addMatterDeadline(id, { label: label.trim(), due_date: day || null });
          setLabel(""); setDay("");
        })}>添加期限</button>
      </fieldset>}

      <fieldset className="lawyer-form" hidden={tab !== "卷宗抽取"} disabled={busy}>
        <h4>卷宗要点抽取</h4>
        <p className="muted">请先完成脱敏。文字或文件提取内容和文件名将由云端 AI 处理，结果保存到本案。</p>
        <label>卷宗文字（至少 20 字）
          <textarea value={excerpt} disabled={!!file} maxLength={20000} rows={6} placeholder="粘贴已脱敏的材料"
            onChange={(e) => { setExcerpt(e.target.value); setConsent(false); }} />
        </label>
        <label>或选择 PDF、DOCX、TXT、MD 文件
          <input ref={fileInput} type="file" disabled={!!excerpt.trim()} accept=".pdf,.docx,.txt,.md"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setConsent(false); }} />
        </label>
        {file && <p>{file.name} <button type="button" className="linkish"
          onClick={() => {
            if (fileInput.current) fileInput.current.value = "";
            setFile(null);
            setConsent(false);
          }}>取消文件</button></p>}
        <label className="check-row">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          已获得授权并完成脱敏，同意本次发送至云端 AI。
        </label>
        <button type="button" className="btn-primary" disabled={!consent || (!file && excerpt.trim().length < 20)}
          onClick={() => void extract()}>{busy ? "处理中…" : file ? "上传文件抽取" : "抽取要点"}</button>
      </fieldset>

      <div hidden={tab !== "意见书"}>
        <ProDraftPanel key={draftVersion} mode="lawyer" linkedMatter={item} seedScene={item.cause || "其他"}
          seedValues={seed} onEdited={() => setDraftEdited(true)}
          onSaved={() => {
            if (!active.current) return;
            setDraftEdited(false);
            void read(); void refresh();
          }} />
      </div>
    </>
  );
}

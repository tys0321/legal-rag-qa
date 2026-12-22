import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatterArtifact, TemplateDetail, TemplateField } from "../api/types";
import { looksLikePhoneField } from "../utils/validation";
import { templateFieldError } from "../utils/templateLibrary";
import ExportButtons from "./ExportButtons";
import MarkdownDoc from "./MarkdownDoc";
import "../styles/caseTemplate.css";

interface Props {
  caseId: number;
  templateId: string;
  initial: Record<string, string>;
  onClean?: () => void;
}

type View = "form" | "edit" | "preview";
const LIMIT = 20000;

function invalid(field: TemplateField, text = "") {
  return templateFieldError(field, text);
}

function fieldName(field: TemplateField) {
  return field.group && !field.label.startsWith(field.group) ? field.group + " · " + field.label : field.label;
}

function warnedMarkdown(text: string, notice: string) {
  const warning = "> " + notice;
  const content = text.trim();
  const stamped = content.split("\n").some(line => line.trim() === warning);
  return stamped ? content : warning + "\n\n" + content;
}

function draftLength(output: string, notice: string) {
  const prefix = "> " + notice + "\n\n";
  if (!output.split(notice).join("").replace(/>/g, "").trim()) return 0;
  return Array.from(output.startsWith(prefix) ? output.slice(prefix.length) : output).length;
}

export default function CaseTemplateEditor({ caseId, templateId, initial, onClean }: Props) {
  const [detail, setDetail] = useState<TemplateDetail | null>(null);
  const [versions, setVersions] = useState<MatterArtifact[]>([]);
  const [values, setValues] = useState(initial);
  const [formDirty, setFormDirty] = useState(false);
  const [edited, setEdited] = useState(false);
  const [view, setView] = useState<View>("form");
  const [markdown, setMarkdown] = useState("");
  const [current, setCurrent] = useState<number | null>(null);
  const [hasDoc, setHasDoc] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const alive = useRef(false);
  const panel = useRef<HTMLDivElement>(null);
  const versionsRef = useRef<HTMLElement>(null);

  useEffect(() => {
    let ignore = false;
    alive.current = true;
    setLoadError(false);
    Promise.all([api.getTemplate(templateId), api.listMatterArtifacts(caseId)]).then(([schema, docs]) => {
      if (ignore) return;
      setDetail(schema);
      setVersions(docs.filter((entry) => entry.matter_id === caseId && entry.kind === "template" &&
        entry.payload.template_id === templateId && typeof entry.payload.markdown === "string"));
    }).catch(() => {
      if (!ignore) setLoadError(true);
    });
    return () => { ignore = true; alive.current = false; };
  }, [caseId, templateId, retry]);

  if (loadError) return (
    <div role="alert">未能加载文书与版本，请重试。
      <button type="button" className="btn-ghost" onClick={() => setRetry((v) => v + 1)}>重新加载</button>
    </div>
  );
  if (!detail) return <p role="status">正在读取文书与版本…</p>;

  const heading = detail.name;
  const watermark = detail.watermark || "AI 生成草稿，须人工审核";
  const output = warnedMarkdown(markdown, watermark);
  const missing = detail.fields.filter((field) => invalid(field, values[field.key]));
  const required = detail.fields.filter((field) => field.required);
  const filled = required.filter((field) => !invalid(field, values[field.key])).length;
  const prefilled = detail.fields.filter((field) => initial[field.key]?.trim());
  const rest = detail.fields.filter((field) => !initial[field.key]?.trim());
  const ordered = [...prefilled, ...rest.filter((f) => f.required), ...rest.filter((f) => !f.required)];
  const count = draftLength(output, watermark);
  const savable = count > 0 && count <= LIMIT;
  const placeholders = markdown.split("【待填写】").length - 1;

  const focusTop = () => requestAnimationFrame(() => {
    if (alive.current) panel.current?.scrollIntoView({ block: "start" });
  });
  const openVersion = (item: MatterArtifact) => {
    if (edited && !window.confirm("当前正文有未保存的修改。放弃修改并打开该版本吗？")) return;
    setMarkdown(String(item.payload.markdown));
    setCurrent(item.id);
    setHasDoc(true);
    setEdited(false);
    setView("edit");
    setError("");
    setNotice("已打开本案版本。编辑后可另存，不会覆盖原件。");
    if (!formDirty) onClean?.();
    focusTop();
  };

  const generate = async () => {
    if (busy || missing.length) return;
    if (edited && !window.confirm("重新生成会替换尚未保存的正文，是否继续？")) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api.fillTemplate(templateId, values);
      if (!alive.current) return;
      if (result.missing_required?.length || !result.markdown.trim()) {
        setError("生成结果不完整，请核对必填项后重试。");
        focusTop();
        return;
      }
      setMarkdown(result.markdown);
      setCurrent(null);
      setHasDoc(true);
      setEdited(false);
      setFormDirty(false);
      setView("edit");
      setNotice("草稿已生成并写入个人文书历史。核对后可保存为本案版本。");
      onClean?.();
      focusTop();
    } catch (e) {
      setError(e instanceof Error ? e.message : "生成失败，原稿已保留。");
      focusTop();
    } finally { setBusy(false); }
  };
  const save = async () => {
    if (!savable || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.addMatterArtifact(caseId, {
        kind: "template", title: heading, payload: { template_id: templateId, markdown: output },
      });
      if (!alive.current) return;
      setVersions((prev) => [saved, ...prev]);
      setCurrent(saved.id);
      setMarkdown(String(saved.payload.markdown));
      setEdited(false);
      setNotice("已保存为本案新版本，可在下方重新打开。");
      if (!formDirty) onClean?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "未能保存版本，修改仍保留在编辑框中。");
      focusTop();
    } finally { setBusy(false); }
  };
  const remove = async (item: MatterArtifact) => {
    if (busy || !window.confirm("确定删除该案件版本？此操作不可恢复，其他版本和个人文书历史仍保留。")) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteMatterArtifact(caseId, item.id);
      setVersions((list) => list.filter((entry) => entry.id !== item.id));
      if (item.id === current) {
        setCurrent(null);
        if (!edited) {
          setHasDoc(false);
          setMarkdown("");
          setView("form");
        }
      }
      setNotice("案件版本已删除。");
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败，请稍后重试。");
      focusTop();
    } finally { setBusy(false); }
  };
  const renderField = (field: TemplateField) => {
    const value = values[field.key] || "";
    const issue = invalid(field, value);
    const phone = field.key !== "merchant_contact" && looksLikePhoneField(field.key, field.label);
    const change = (raw: string) => {
      setValues((old) => ({ ...old, [field.key]: raw }));
      setFormDirty(true);
      setError("");
      setNotice("");
    };
    return (
      <label key={field.key} className={field.type === "textarea" ? "wide-field" : ""}>
        <span>{fieldName(field)} {field.required && <b>*</b>}
          {initial[field.key]?.trim() && <small>来自案件</small>}
        </span>
        {field.type === "textarea" ? (
          <textarea rows={3} placeholder={field.placeholder} required={field.required} value={value}
            name={field.key} onChange={(e) => change(e.target.value)} />
        ) : (
          <input type={phone ? "tel" : "text"} required={field.required} value={value} name={field.key}
            placeholder={phone ? "手机号或带区号的座机" : field.placeholder} onChange={(e) => change(e.target.value)} />
        )}
        {issue && value && <span className="field-error">{issue}</span>}
      </label>
    );
  };

  return (
    <div className="lead-panel templates-panel case-template" ref={panel}>
      <div className="case-flex">
        <h2>{heading}</h2>
        {versions.length > 0 && <button type="button" className="btn-ghost"
          onClick={() => versionsRef.current?.scrollIntoView({ block: "start" })}>
          查看版本（{versions.length}）
        </button>}
        {hasDoc && <button type="button" className="btn-ghost" disabled={busy}
          onClick={() => { setView(view === "form" ? "edit" : "form"); setError(""); setNotice(""); }}>
          {view === "form" ? "返回当前正文" : "返回表单"}
        </button>}
      </div>
      <p className="muted">{watermark}。核对内容后再使用，系统不会替你提交文书。</p>
      {error && <p role="alert" className="form-msg error">{error}</p>}
      {notice && <p role="status" className="case-notice">{notice}</p>}
      {view === "form" ? (
        <fieldset className="lawyer-form" disabled={busy}>
          <div className="case-flex">
            <h3>核对信息</h3><span>必填项已完成 {filled}/{required.length}</span>
          </div>
          <p className="muted">带 * 的项目必须填写。请核对案件信息，尤其是事实与诉求。修改仅用于本次文书。</p>
          {edited && <p className="draft-alert">正文有未保存的修改。返回当前正文即可继续编辑。</p>}
          <div className="template-grid">{ordered.map(renderField)}</div>
          {missing.length > 0 && <p className="muted">还需填写或修正　{missing.map(fieldName).join("、")}</p>}
          <button className="btn-primary" type="button" disabled={busy || missing.length > 0}
            onClick={() => void generate()}>{busy ? "处理中…" : "生成草稿并保存到文书历史"}</button>
          <p className="muted">生成后，文书和表单信息会保存在个人文书历史中。本案版本需另行保存。</p>
        </fieldset>
      ) : (
        <section className="case-document">
          <div className="case-flex">
            <h3>{view === "edit" ? "编辑正文" : "文书预览"}</h3>
            <button type="button" className="btn-ghost" disabled={busy}
              onClick={() => { setView(view === "edit" ? "preview" : "edit"); focusTop(); }}>
              {view === "edit" ? "预览修改" : "继续编辑"}
            </button>
          </div>
          {formDirty && <p className="draft-alert">表单另有修改，当前正文未自动更新。如需应用，请返回表单重新生成。</p>}
          {view === "edit" ?
            <textarea aria-label="文书正文" disabled={busy} value={markdown} rows={16}
              onChange={(e) => { setMarkdown(e.target.value); setEdited(true); setError(""); setNotice(""); }} />
            : <MarkdownDoc markdown={output} className="template-preview-doc" />}
          <div className="case-flex muted">
            <span>{edited ? "修改暂未保存" : current ? "本案已保存版本" : "草稿未存入本案"}</span>
            <span>{count} / {LIMIT} 字</span>
          </div>
          {placeholders > 0 && <p className="draft-alert">正文还有 {placeholders} 处「待填写」，请核对并补充或删除。</p>}
          {!savable && <p className="form-msg error">请填写正文，并控制在 {LIMIT} 字以内。</p>}
          <div className="btn-row">
            <button type="button" className="btn-primary" disabled={busy || !savable || (!!current && !edited)}
              onClick={() => void save()}>保存为新版本</button>
            <ExportButtons title={heading} markdown={savable ? output : ""} />
            <button type="button" className="btn-ghost" disabled={!savable} onClick={async () => {
              try { await navigator.clipboard.writeText(output); setNotice("已复制当前正文。"); }
              catch { setError("复制失败，请手动复制。"); }
            }}>复制文本</button>
          </div>
          <p className="muted">仅保存或导出当前正文，草稿提示会随文书保留。下载不会自动保存修改。</p>
        </section>
      )}
      <section className="case-versions" ref={versionsRef}>
        <h3>本案文书版本（{versions.length}）</h3>
        {!versions.length && <p className="muted">暂无保存版本。生成或编辑后，点击「保存为新版本」。</p>}
        {versions.map((version) => (
          <div className="case-version-row" key={version.id}>
            <div>
              <strong>版本 #{version.id}{current === version.id && " · 当前"}</strong>
              <span className="muted"> · {draftLength(String(version.payload.markdown), watermark)} 字</span>
              <time>{version.created_at.replace("T", " ").slice(0, 19)}</time>
            </div>
            <div className="btn-row">
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => openVersion(version)}>打开版本</button>
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => void remove(version)}>删除版本</button>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { TemplateDetail, TemplateFillResult } from "../api/types";
import { canPrintTemplate, groupFields, templateFieldError, type TemplateValues } from "../utils/templateLibrary";
import { looksLikePhoneField } from "../utils/validation";
import MarkdownDoc from "./MarkdownDoc";
import ExportButtons from "./ExportButtons";

type Props = {
  id: string;
  values: TemplateValues;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onChange: (values: TemplateValues, dirty: boolean) => void;
  onSave: () => void;
};

export default function TemplateForm({ id, values, busy, setBusy, onChange, onSave }: Props) {
  const [detail, setDetail] = useState<TemplateDetail>();
  const [example, setExample] = useState(false);
  const [result, setResult] = useState<TemplateFillResult>();
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [action, setAction] = useState("");
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const preview = useRef<HTMLDivElement>(null);
  const form = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    api.getTemplate(id).then(data => {
      if (data.id !== id) throw new Error("模板内容不匹配，请重新选择。");
      if (!cancelled) setDetail(data);
    }).catch(e => {
      if (!cancelled) setError(e instanceof Error ? e.message : "加载模板失败");
    });
    return () => { cancelled = true; };
  }, [id]);

  if (!detail) return error ? <p className="form-msg error" role="alert">{error}</p> : <p>模板加载中…</p>;

  // 示例只读，切换时保留用户自己的输入。历史数据只取当前模板中仍然存在的字段。
  const fields: TemplateValues = Object.fromEntries(detail.fields.map(f =>
    [f.key, example ? f.example || "" : values[f.key] || ""]));
  const required = detail.fields.filter(f => f.required);
  const completed = required.filter(f => !templateFieldError(f, fields[f.key])).length;
  const problems = detail.fields.filter(f => templateFieldError(f, fields[f.key]));
  const printable = result && canPrintTemplate(detail, result, fields, example, confirmed);

  function resetPreview() {
    setResult(undefined);
    setConfirmed(false);
    setError("");
  }

  function toggleExample() {
    resetPreview();
    setExample(!example);
    setTouched({});
    form.current?.scrollIntoView({ block: "start" });
  }

  async function run(task: "preview" | "save" | "blank" | "docx" | "pdf") {
    if (!detail || busy) return;
    setBusy(true);
    setAction(task);
    setError("");
    try {
      if (task === "blank") {
        await api.blankTemplate(id, detail.name);
      } else if (task === "docx" || task === "pdf") {
        if (printable) await api.printTemplate(id, detail.name, fields, task);
      } else {
        if (example && task === "save") return;
        resetPreview();
        const doc = task === "save" ? await api.fillTemplate(id, fields) : await api.previewTemplate(id, fields);
        if (doc.id !== id || !doc.markdown) throw new Error("返回的文书与当前模板不匹配，请重新预览。");
        setResult(doc);
        if (task === "save") {
          onChange(fields, false);
          onSave();
          setSaved(true);
        }
        requestAnimationFrame(() => preview.current?.scrollIntoView({ block: "start" }));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败，请重试");
    } finally {
      setBusy(false);
    }
  }

  async function copyDraft() {
    if (!result) return;
    setAction("copy");
    setError("");
    try {
      await navigator.clipboard.writeText(result.markdown);
      window.dispatchEvent(new CustomEvent("app:toast", { detail: { message: "已复制草稿", type: "success" } }));
    } catch {
      setError("复制失败，请手动选择文书内容并复制。");
    }
  }

  return (
    <div ref={form} className="tpl-form">
      <header>
        <h3>{detail.name}</h3>
        <p>{detail.description}</p>
        <div className="tpl-actions">
          {detail.printable && <button className="btn-ghost" type="button" disabled={busy} onClick={() => void run("blank")}>
            {busy && action === "blank" ? "下载中…" : "下载空白 Word"}
          </button>}
          {detail.fields.some(f => f.example) && <button className="btn-ghost" type="button" disabled={busy} onClick={toggleExample}>
            {example ? "返回我的填写" : "查看填写示例"}
          </button>}
        </div>
        {action === "blank" && error && <p className="form-msg error" role="alert">{error}</p>}
      </header>
      {!!detail.checklist?.length && <details className="tpl-tips" open>
        <summary>填写前请准备</summary>
        <ul>{detail.checklist.map(item => <li key={item}>{item}</li>)}</ul>
      </details>}
      {!!detail.references?.length && <div className="tpl-references">
        <span>参考资料</span>
        {detail.references.map(ref => <a key={ref.url} href={ref.url} target="_blank" rel="noopener noreferrer">{ref.label} ↗</a>)}
      </div>}
      {example ? <p className="opinion-watermark" role="status">只读示例 · 仅供了解填写方法。返回后保留你原来的输入。</p>
        : <div className="tpl-progress">
          <span>已完成 {completed} / {required.length} 项必填内容</span>
          <progress max={required.length || 1} value={completed} aria-label="必填项完成度" />
        </div>}
      {groupFields(detail.fields).map(([group, members]) => (
        <section key={group} className="tpl-group">
          <h4>{group}</h4>
          {members.map(f => {
            const issue = !example && (touched[f.key] || result) ? templateFieldError(f, fields[f.key]) : "";
            const input = {
              value: fields[f.key], name: f.key, readOnly: example, disabled: busy,
              placeholder: f.placeholder || "", autoComplete: "off", "aria-required": f.required,
              "aria-invalid": !!issue, "aria-describedby": issue ? "issue-" + f.key : undefined,
              onBlur: () => setTouched(prev => ({ ...prev, [f.key]: true })),
              onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
                resetPreview();
                setSaved(false);
                const next = { ...fields, [f.key]: e.target.value };
                onChange(next, Object.values(next).some(Boolean));
              },
            };
            return <label key={f.key} className={f.type === "textarea" ? "tpl-wide" : ""}>
              <span>{f.label}{f.required && <b aria-hidden="true"> *</b>}</span>
              {f.type === "textarea" ? <textarea {...input} rows={4} /> :
                <input {...input} inputMode={f.key !== "merchant_contact" && looksLikePhoneField(f.key, f.label)
                  ? "tel" : f.key === "copies" ? "numeric" : undefined} />}
              {issue && <span className="field-error" id={"issue-" + f.key}>{issue}</span>}
            </label>;
          })}
        </section>
      ))}
      <div className="tpl-actions">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void run("preview")}>
          {busy && action === "preview" ? "预览中…" : example ? "预览示例文书" : "预览文书"}
        </button>
        {example ? <button className="btn-ghost" type="button" disabled={busy} onClick={toggleExample}>返回我的填写</button> :
          <button type="button" className="btn-ghost" disabled={busy || saved || !Object.values(fields).some(value => value.trim())}
            onClick={() => void run("save")}>
            {busy && action === "save" ? "保存中…" : saved ? "已保存到我的记录" : "保存到我的记录"}
          </button>}
      </div>
      {!example && <p className="muted">* 为必填项。可以先预览或保存未填完的草稿。预览和下载不会自动保存。</p>}
      {result && <div className="tpl-result" ref={preview}>
        <h3>{example ? "填写示例" : detail.printable && result.print_text ? "打印正文预览" : "草稿预览"}</h3>
        {example && <p className="opinion-watermark">虚构示例，仅供参考，不能下载打印稿。</p>}
        {detail.printable && result.print_text ? <div className="tpl-paper">{result.print_text}</div>
          : <MarkdownDoc markdown={result.markdown} className="template-preview-doc" />}
        {!example && detail.printable && (problems.length || result.missing_required?.length ?
          <div role="status">
            <p className="form-msg error">请核对并补全以下内容，再预览下载打印稿。{(problems.length
              ? problems.map(f => f.label) : result.missing_required).join("、")}</p>
            <button className="btn-ghost" type="button" onClick={() => form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()}>
              返回修改
            </button>
          </div>
        : result.print_text && <>
          <label className="tpl-confirm">
            <input type="checkbox" checked={confirmed} disabled={busy} onChange={e => setConfirmed(e.target.checked)} />
            我已核对正文和填写信息，确认下载无水印打印稿。
          </label>
          <div className="tpl-actions">
            {(["docx", "pdf"] as const).map(format => <button type="button" key={format} disabled={busy || !printable}
              className={format === "docx" ? "btn-primary" : "btn-ghost"} onClick={() => void run(format)}>
              {busy && action === format ? "下载中…" : format === "docx" ? "下载 Word" : "下载 PDF"}
            </button>)}
          </div>
        </>)}
        {result.disclaimer && <p className="muted">{result.disclaimer}</p>}
        {!example && <details open={!detail.printable}>
          <summary>复制或导出带水印的草稿</summary>
          <div className="tpl-actions">
            <button className="btn-ghost" type="button" onClick={() => void copyDraft()}>复制草稿</button>
            <ExportButtons title={result.name + "（草稿）"} markdown={result.markdown} />
          </div>
        </details>}
      </div>}
      {action !== "blank" && error && <p className="form-msg error" role="alert">{error}</p>}
    </div>
  );
}

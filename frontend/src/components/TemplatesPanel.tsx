// 文书模板：选模板 → 填槽位 → 预览 / 回看历史

import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { TemplateFillResult, TemplateSummary } from "../api/types";
import WorkHistory from "./WorkHistory";
import ExportButtons from "./ExportButtons";
import MarkdownDoc from "./MarkdownDoc";
import CaseTemplateEditor from "./CaseTemplateEditor";
import { findTemplates, type TemplateValues } from "../utils/templateLibrary";
import TemplateForm from "./TemplateForm";
import "../styles/templateLibrary.css";

interface Props {
  caseId?: number;
  audience?: string;
  title?: string;
  prefill?: { templateId: string; values: Record<string, string> };
  onGenerated?: () => void;
  onDirty?: (dirty: boolean) => void;
}

type FillPayload = TemplateFillResult & {
  filled_fields?: Record<string, string>;
};

export default function TemplatesPanel(props: Props) {
  const { caseId, prefill, onGenerated } = props;
  if (caseId && prefill) {
    return <CaseTemplateEditor key={`${caseId}-${prefill.templateId}`} caseId={caseId}
      templateId={prefill.templateId} initial={prefill.values} onClean={onGenerated} />;
  }
  return <TemplateLibrary key={props.audience || "user"} {...props} />;
}


type Draft = { values: TemplateValues; dirty: boolean };

function TemplateLibrary({ audience = "user", title, prefill, onGenerated, onDirty }: Props) {
  const [items, setItems] = useState<TemplateSummary[]>();
  const [selectedId, setSelectedId] = useState(prefill?.templateId || "");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [drafts, setDrafts] = useState<Record<string, Draft>>(() => prefill
    ? { [prefill.templateId]: { values: prefill.values, dirty: false } } : {});
  const [history, setHistory] = useState<{ id: number; result: FillPayload }>();
  const [revision, setRevision] = useState(0);
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const editor = useRef<HTMLDivElement>(null);
  const historyPreview = useRef<HTMLDivElement>(null);
  const dirty = Object.values(drafts).some(draft => draft.dirty);

  useEffect(() => { onDirty?.(dirty); }, [onDirty, dirty]);
  useEffect(() => () => onDirty?.(false), [onDirty]);

  useEffect(() => {
    if (prefill) return;
    let cancelled = false;
    api.listTemplates(audience).then(res => {
      if (cancelled) return;
      setItems(res.items);
      setSelectedId(res.items[0]?.id || "");
    }).catch(e => {
      if (!cancelled) setError(e instanceof Error ? e.message : "加载模板失败");
    });
    return () => { cancelled = true; };
  }, [audience, prefill]);

  function selectTemplate(id: string) {
    setSelectedId(id);
    requestAnimationFrame(() => editor.current?.scrollIntoView({ block: "start" }));
  }

  function restore(result: FillPayload) {
    const { id, filled_fields } = result;
    if (!filled_fields || busy) return;
    if (drafts[id]?.dirty && !window.confirm("继续填写历史记录会替换这份模板中未保存的内容。确定继续吗？")) return;
    setDrafts(prev => ({ ...prev, [id]: { values: filled_fields, dirty: false } }));
    setRevision(n => n + 1);
    setQuery("");
    setCategory("");
    setHistory(undefined);
    selectTemplate(id);
  }

  const matches = findTemplates(items || [], query, category);
  return (
    <div className="lead-panel templates-panel">
      <h2>{title || "文书模板"}</h2>
      <p className="muted">选择文书，填写后预览。只有点击「保存到我的记录」才会保存填写内容。</p>
      {!prefill && <>
        <details className="tpl-history">
          <summary>我的文书记录</summary>
          <WorkHistory kind="template" tick={tick} activeId={history?.id} onOpen={(payload, meta) => {
            setHistory({ id: meta.id, result: payload as unknown as FillPayload });
            requestAnimationFrame(() => historyPreview.current?.scrollIntoView({ block: "start" }));
          }} />
          {history && <div className="tpl-history-preview" ref={historyPreview}>
            <h3>{history.result.name} · 历史草稿</h3>
            {history.result.markdown ? <>
              <MarkdownDoc markdown={history.result.markdown} className="template-preview-doc" />
              <ExportButtons title={history.result.name + "（草稿）"} markdown={history.result.markdown} />
            </> : <p>记录中没有可预览的文书内容。</p>}
            <div className="tpl-actions">
              {history.result.filled_fields && items?.some(item => item.id === history.result.id) &&
                <button type="button" className="btn-primary" disabled={busy} onClick={() => restore(history.result)}>继续填写</button>}
              <button type="button" className="btn-ghost" onClick={() => setHistory(undefined)}>关闭历史预览</button>
            </div>
          </div>}
        </details>
        {error ? <p className="form-msg error" role="alert">{error}</p> : !items
          ? <p className="muted">模板加载中…</p> : !items.length
          ? <p className="muted">暂无可用模板</p> : <>
            <div className="tpl-filters">
              <input type="search" aria-label="搜索文书模板" placeholder="搜索文书名称、用途" value={query}
                onChange={e => setQuery(e.target.value)} />
              <select aria-label="文书分类" value={category} onChange={e => setCategory(e.target.value)}>
                <option value="">全部分类</option>
                {Array.from(new Set(items.map(item => item.category))).map(cat => <option key={cat}>{cat}</option>)}
              </select>
            </div>
            <div className="template-picker">
              {matches.map(item => (
                <button key={item.id} type="button" disabled={busy} aria-pressed={item.id === selectedId}
                  className={"template-chip" + (item.id === selectedId ? " active" : "")} onClick={() => selectTemplate(item.id)}>
                  <span className="template-chip-name">{item.name}</span>
                  <span className="template-chip-cat">{item.category} · {drafts[item.id]?.dirty ? "未保存" : item.field_count + " 项"}</span>
                </button>
              ))}
            </div>
            {!matches.length && <p className="muted" role="status">未找到匹配的模板，请换个关键词或分类。</p>}
          </>}
      </>}
      <div ref={editor} className="tpl-editor" hidden={!prefill && !matches.some(item => item.id === selectedId)}>
        {selectedId && <TemplateForm key={selectedId + "-" + revision} id={selectedId}
          values={drafts[selectedId]?.values || {}} busy={busy} setBusy={setBusy}
          onChange={(values, dirty) => setDrafts(prev => ({ ...prev, [selectedId]: { values, dirty } }))}
          onSave={() => {
            setTick(n => n + 1);
            onGenerated?.();
          }} />}
      </div>
    </div>
  );
}

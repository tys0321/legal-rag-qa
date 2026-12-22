import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaseEntry, MatterItem, UserMatterData, UserMatterDraft } from "../api/types";
import TemplatesPanel from "./TemplatesPanel";
import CalculatorsPanel from "./CalculatorsPanel";
import CaseDocuments, { type CaseDocumentTab } from "./CaseDocuments";
import CaseTimeline from "./CaseTimeline";
import CaseDashboard from "./CaseDashboard";
import CaseAssistant from "./CaseAssistant";
import { checkedList, type ListField, type OpenEntry } from "../utils/caseOverview";
import "../styles/userMatters.css";

interface Props {
  sessionId: string | null;
  onDirty: (dirty: boolean) => void;
  onReturn: () => void;
  onResume: (id: string) => Promise<boolean>;
}

const documents = {
  labor_arbitration: "劳动人事争议仲裁申请书",
  consumer_complaint: "消费投诉书",
  civil_complaint: "民事起诉状",
};
type DocumentId = keyof typeof documents;
type Tool = DocumentId | "overtime_pay" | "timeline" | CaseDocumentTab;

function readCase(item: MatterItem): UserMatterDraft {
  const data = item.meta as Partial<UserMatterData>;
  return {
    title: item.title, cause: item.cause, role_mode: "user",
    meta: {
      session_id: data.session_id || "",
      summary: data.summary || "",
      claims: data.claims || "",
      monthly_wage: data.monthly_wage || "",
      materials: data.materials || [],
      todos: data.todos || [],
      events: data.events,
    },
  };
}

function templateValues(id: DocumentId, data: UserMatterData): Record<string, string> {
  const evidence = data.materials.filter((item) => item.done).map((item) => item.label).join("\n");
  return id === "consumer_complaint"
    ? { problem: data.summary, demands: data.claims, evidence }
    : { facts: data.summary, claims: data.claims, evidence };
}

function progress(list: CaseEntry[]) {
  return `${list.filter((entry) => entry.done).length}/${list.length}`;
}

function Checklist({ title, items, update }: {
  title: string;
  items: CaseEntry[];
  update: (items: CaseEntry[]) => void;
}) {
  const replace = (index: number, entry: CaseEntry) => update(items.map((e, i) => i === index ? entry : e));
  return (
    <div className="case-checks">
      <div className="case-flex">
        <h3>{title} <small>{progress(items)}</small></h3>
        <button type="button" className="btn-ghost" disabled={items.length >= 50}
          onClick={() => update([...items, { label: "", done: false }])}>＋ 添加{title}</button>
      </div>
      {!items.length && <p>尚未添加{title}</p>}
      {items.map((item, i) => (
        <div key={i} className="case-row">
          <input type="checkbox" checked={item.done} aria-label={`勾选${title} ${i + 1}`}
            onChange={(e) => replace(i, { ...item, done: e.target.checked })} />
          <input aria-label={`${title} ${i + 1}`} maxLength={200} value={item.label} placeholder={`填写${title}名称`}
            onChange={(e) => replace(i, { ...item, label: e.target.value })} />
          {item.due_date && <time title="计划日期" dateTime={item.due_date}>{item.due_date}</time>}
          <button type="button" aria-label={`移除${title} ${i + 1}`} onClick={() => update(items.filter((_, n) => n !== i))}>
            移除
          </button>
        </div>
      ))}
    </div>
  );
}

export default function MyMattersPanel({ sessionId, onDirty, onReturn, onResume }: Props) {
  const [cases, setCases] = useState<MatterItem[]>([]);
  const [saved, setSaved] = useState<MatterItem | null>(null);
  const [draft, setDraft] = useState<UserMatterDraft | null>(null);
  const [busy, setBusy] = useState(true);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [tool, setTool] = useState<Tool | null>(null);
  const [toolDirty, setToolDirty] = useState(false);
  const [edited, setEdited] = useState(false);
  const [suggestion, setSuggestion] = useState("");
  const [fromAssistant, setFromAssistant] = useState(false);
  const [reportId, setReportId] = useState<number | undefined>();
  const [undo, setUndo] = useState<{ task: OpenEntry; key: ListField } | null>(null);
  const top = useRef<HTMLDivElement>(null);
  const dirty = edited || toolDirty;
  const leave = () => !dirty || window.confirm("有未保存的更改，确定放弃并离开吗？");

  useEffect(() => {
    onDirty(dirty);
    return () => onDirty(false);
  }, [dirty, onDirty]);

  useEffect(() => {
    top.current?.scrollIntoView({ block: "start" });
  }, [tool, saved?.id, !!draft]);

  const open = (item: MatterItem | null, message = "") => {
    setUndo(null);
    setSaved(item);
    setDraft(item ? readCase(item) : null);
    setEdited(false);
    setError("");
    setNotice(message);
  };

  const existingNotice = "本次咨询已建档，已打开原案件。新对话内容不会覆盖已保存的信息。";
  useEffect(() => {
    let ignore = false;
    async function init() {
      try {
        const list = await api.listMatters("user");
        if (ignore) return;
        setCases(list);
        if (!sessionId) return;
        const prior = list.find((item) => item.meta.session_id === sessionId);
        if (prior) {
          open(prior, existingNotice);
          return;
        }
        const preview = await api.previewMatter(sessionId);
        if (!ignore) setDraft(preview);
      } catch (e) {
        if (!ignore) setError(e instanceof Error ? e.message : "暂时无法读取案件");
      } finally {
        if (!ignore) setBusy(false);
      }
    }
    void init();
    return () => { ignore = true; };
  }, [sessionId]);

  const commit = (item: MatterItem, message: string) => {
    setCases((prev) => [item, ...prev.filter((row) => row.id !== item.id)]);
    open(item, message);
  };

  const perform = async (operation: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await operation();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  };

  const mark = (task: OpenEntry, key: ListField, done = true) => perform(async () => {
    const latest = await api.getMatter(task.item.id);
    const list = checkedList(latest, key, task.index, task.entry, done);
    const updated = await api.updateMatter(latest.id, { meta: { [key]: list } });
    const message = (done ? key === "todos" ? "已完成" : "已备齐" : "已撤销") + "「" + task.entry.label + "」";
    setCases(prev => prev.map(row => row.id === updated.id ? updated : row));
    if (saved) open(updated, message);
    else setNotice(message);
    setUndo(done ? { key, task: { item: updated, entry: list[task.index], index: task.index } } : null);
  });
  const confirmation = notice && <div className="case-notice case-flex" role="status">
    <span>{notice}</span>
    {undo && <button type="button" className="overview-link" disabled={busy}
      onClick={() => void mark(undo.task, undo.key, false)}>撤销</button>}
  </div>;

  if (!draft) {
    return (
      <div className="case-home" ref={top}>
        <div className="case-flex overview-heading">
          <h2>我的案件</h2>
          {cases.length > 0 && <button type="button" className="btn-primary" onClick={onReturn} disabled={busy}>前往咨询</button>}
        </div>
        <p>仅你可见。概览统计进行中的案件，已关闭的案件可在下方查阅。</p>
        {confirmation}
        {error && <p role="alert" className="form-msg error">{error}</p>}
        {busy && !cases.length ? <p role="status">正在读取案件…</p> : !cases.length ? (
          <div className="case-empty">
            <h3>{error ? "暂时无法显示案件" : "还没有保存的案件"}</h3>
            <p>在咨询中点击「保存为案件」，即可整理案情、材料和待办。</p>
            <button className="btn-primary" type="button" onClick={onReturn}>前往智能咨询</button>
          </div>
        ) : <CaseDashboard cases={cases} onOpen={row => { if (!busy) open(row); }}
          onDone={task => mark(task, "todos")} />}
      </div>
    );
  }

  const { meta } = draft;
  const closed = saved?.status === "closed";
  const change = (patch: Partial<UserMatterDraft>) => {
    setDraft({ ...draft, ...patch });
    setEdited(true);
    setNotice("");
    setError("");
  };
  const changeMeta = (patch: Partial<UserMatterData>) => change({ meta: { ...meta, ...patch } });
  const save = () => perform(async () => {
    const clean = (list: CaseEntry[]) => list.map((entry) => ({ ...entry, label: entry.label.trim() }));
    const payload = {
      ...draft,
      title: draft.title.trim(),
      cause: draft.cause.trim(),
      meta: { ...meta, monthly_wage: meta.monthly_wage.trim(), materials: clean(meta.materials), todos: clean(meta.todos) },
    };
    if (saved) {
      const { title, cause, meta: updated } = payload;
      commit(await api.updateMatter(saved.id, { title, cause, meta: updated }), "案件更改已保存");
      return;
    }
    try {
      commit(await api.createMatter(payload), "案件已保存，仅你自己可见。");
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) throw e;
      const list = await api.listMatters("user");
      const existing = list.find((row) => row.meta.session_id === meta.session_id);
      if (!existing) throw e;
      setCases(list);
      open(existing, existingNotice);
    }
  });
  const invalid = !draft.title.trim() ? "请填写案件标题。" :
    [...meta.materials, ...meta.todos].some((e) => !e.label.trim()) ? "请填写或移除空白的材料和待办。" :
      meta.monthly_wage && (!/^\d+(\.\d+)?$/.test(meta.monthly_wage.trim()) || Number(meta.monthly_wage) <= 0)
        ? "月工资请填写大于零的金额，无法确认时请留空。" : "";
  const goBack = () => {
    if (!leave()) return;
    if (saved) open(null);
    else onReturn();
  };
  const remove = () => {
    if (!saved || !window.confirm(`确定删除「${saved.title}」及其清单、时间线、材料摘录、追问记录、分析报告和文书版本吗？删除后无法恢复。原咨询、工具历史、律师咨询及其草稿将保留。`)) return;
    void perform(async () => {
      await api.deleteMatter(saved.id);
      setCases((prev) => prev.filter((item) => item.id !== saved.id));
      open(null, "已删除案件");
    });
  };
  const backFromTool = () => {
    if (!leave()) return;
    setSuggestion("");
    setFromAssistant(false);
    setReportId(undefined);
    setToolDirty(false);
    setTool(null);
  };
  if (tool && saved) {
    if (tool === "evidence" || tool === "opinion" || tool === "lawyer" || tool === "timeline") {
      return (
        <div className="case-tools" ref={top}>
          <div className="case-flex case-heading">
            <button type="button" className="btn-ghost" onClick={backFromTool}>← 返回案件</button>
            <strong>{saved.title}</strong>
          </div>
          {tool === "timeline"
            ? <CaseTimeline key={saved.id} item={saved} meta={meta} onDirty={setToolDirty} suggestedTask={suggestion}
                showTasks={fromAssistant}
                onUpdate={item => commit(item, "")} />
            : <CaseDocuments tab={tool} key={`${saved.id}-${tool}`} caseId={saved.id}
                draft={draft} onDirty={setToolDirty} reportId={reportId} />}
          <button type="button" className="btn-ghost" onClick={backFromTool}>← 返回案件</button>
        </div>
      );
    }
    return (
      <div className="case-tools" ref={top}>
        <button className="btn-ghost" type="button" onClick={backFromTool}>← 返回案件</button>
        <div className="case-notice">
          来自「{saved.title}」。{tool === "overtime_pay"
            ? "已带入确认的月工资。计算结果保存在个人工具历史中，不会修改案件。"
            : "已预填摘要、诉求及勾选的材料名称。生成后可编辑、下载或另存到本案，不会修改原案情。"}
        </div>
        <div onChangeCapture={() => setToolDirty(true)}>
          {tool === "overtime_pay" ? (
            <CalculatorsPanel key={saved.id} title="加班费估算" monthlyWage={meta.monthly_wage}
              onCalculated={() => setToolDirty(false)} />
          ) : (
            <TemplatesPanel key={saved.id} caseId={saved.id} prefill={{ templateId: tool, values: templateValues(tool, meta) }}
              onGenerated={() => setToolDirty(false)} />
          )}
        </div>
        <button className="btn-ghost" type="button" onClick={backFromTool}>← 返回案件</button>
      </div>
    );
  }
  const facts = [draft.title, meta.summary, meta.claims].join(" ");
  const recommended = /劳动|用工|加班/.test(draft.cause) && !/社保|社会保险/.test(facts) ? "labor_arbitration"
    : /消费/.test(draft.cause) ? "consumer_complaint" : null;
  return (
    <div className="case-editor" ref={top}>
      <div className="case-flex">
        <button type="button" className="btn-ghost" onClick={goBack} disabled={busy}>
          {saved ? "← 案件列表" : "← 返回咨询"}
        </button>
        <span className={`status-pill ${closed ? "st-closed" : "st-open"}`}>
          {!saved ? "待确认" : closed ? "已关闭" : "进行中"}
        </span>
      </div>
      <h2>{saved ? saved.title : "核对案件信息"}</h2>
      <p>{saved ? "私人档案 · 修改后请保存。继续咨询不会自动改写案件。"
        : "请核对并修改从咨询整理出的信息。确认保存后才会创建私人档案，不会向律师发布。"}</p>
      {confirmation}
      {saved && !closed && !edited && <fieldset className="assistant-wrap" disabled={busy}>
        <CaseAssistant item={saved} onOpen={(target, report) => {
          setFromAssistant(true);
          setReportId(report);
          setTool(target);
        }}
          onCheck={(key, index) => void mark({ item: saved, index, entry: meta[key][index] }, key)}
          onAdd={text => {
            if (meta.todos.length >= 50) {
              setError("已达到 50 项待办上限，请在清单中移除不需要的项目。");
              return;
            }
            setSuggestion(text);
            setToolDirty(true);
            setTool("timeline");
          }} />
      </fieldset>}
      {saved && <fieldset className="case-actions" disabled={busy || edited}>
        <h3>案件工具</h3>
        <div className="case-destinations">
          <button type="button" onClick={() => setTool("evidence")}>
            <strong>材料摘录</strong><span>上传文件，本地识别后核对</span>
          </button>
          <button type="button" onClick={() => setTool("timeline")}>
            <strong>案件时间线</strong><span>核对事件与材料，安排待办</span>
          </button>
          <button type="button" onClick={() => setTool("opinion")}>
            <strong>分析报告</strong><span>{closed ? "查看追问记录和历史报告" : "回答追问，选择新进展更新分析"}</span>
          </button>
          <button type="button" onClick={() => setTool("lawyer")}>
            <strong>找律师</strong><span>整理摘要，存为草稿或确认发布</span>
          </button>
        </div>
        <div className="btn-row">
          {meta.session_id && <button type="button" className="btn-primary" onClick={() => void perform(async () => {
            if (!await onResume(meta.session_id)) setError("原咨询已删除或暂时无法打开。案件仍保留在这里。");
          })}>回到原对话继续咨询</button>}
          {recommended && <button type="button" className="btn-ghost" onClick={() => setTool(recommended)}>
            {documents[recommended]}
          </button>}
          {recommended === "labor_arbitration" && /加班|超时工作/.test(facts) && meta.monthly_wage && Number(meta.monthly_wage) > 0 &&
            <button type="button" className="btn-ghost" onClick={() => setTool("overtime_pay")}>估算加班费</button>}
          <select aria-label="选择其他文书" value="" onChange={(e) => {
            if (e.target.value) setTool(e.target.value as DocumentId);
          }}>
            <option value="">选择文书模板</option>
            {(Object.keys(documents) as DocumentId[]).filter((id) => id !== recommended)
              .map((id) => <option key={id} value={id}>{documents[id]}</option>)}
          </select>
        </div>
        <p>{edited ? "请先保存更改，再使用工具或继续咨询。" : "文书仅预填已勾选的材料名称，不包含文件摘录。请自行核对适用性。"}</p>
      </fieldset>}
      <fieldset className="case-fields" disabled={busy || closed}>
        <div className="case-grid">
          <label>案件标题（必填）
            <input maxLength={200} value={draft.title} onChange={(e) => change({ title: e.target.value })} />
          </label>
          <label>类别
            <input maxLength={64} value={draft.cause} onChange={(e) => change({ cause: e.target.value })} />
          </label>
        </div>
        <label>案情摘要
          <textarea rows={4} value={meta.summary} maxLength={5000} onChange={(e) => changeMeta({ summary: e.target.value })} />
        </label>
        <label>我的诉求
          <textarea rows={2} value={meta.claims} maxLength={2000} placeholder="想解决什么问题？"
            onChange={(e) => changeMeta({ claims: e.target.value })} />
        </label>
        {(recommended === "labor_arbitration" || meta.monthly_wage) &&
          <label>月工资（元，可选）
            <input inputMode="decimal" value={meta.monthly_wage} placeholder="仅填写明确的月薪，勿填写欠薪总额"
              onChange={(e) => changeMeta({ monthly_wage: e.target.value })} />
          </label>}
        <p>请勾选已经备好的材料和已完成的待办。材料清单只记录名称。</p>
        <div className="case-grid">
          <Checklist title="材料" items={meta.materials} update={(materials) => changeMeta({ materials })} />
          <Checklist title="待办" items={meta.todos} update={(todos) => changeMeta({ todos })} />
        </div>
      </fieldset>
      <div className={saved && !edited && !error ? "case-footer case-footer-idle" : "case-footer"}>
        {error && <p className="form-msg error" role="alert">{error}</p>}
        {invalid && <p className="form-msg error">{invalid}</p>}
        <div className="btn-row">
          {!closed && <button type="button" className="btn-primary" disabled={busy || !!invalid || (!!saved && !edited)}
            onClick={() => void save()}>{busy ? "处理中…" : saved ? "保存更改" : "确认保存"}</button>}
          {saved && <>
            {edited && <button type="button" className="btn-ghost" disabled={busy} onClick={() => {
              if (leave()) open(saved);
            }}>放弃更改</button>}
            <button type="button" className="btn-ghost" disabled={busy || edited}
              onClick={() => void perform(async () => {
                commit(await api.updateMatter(saved.id, { status: closed ? "open" : "closed" }),
                  closed ? "案件已重新开启" : "案件已关闭，重新开启后可继续编辑。");
              })}>{closed ? "重新开启" : "关闭案件"}</button>
            <button type="button" className="btn-ghost danger" disabled={busy} onClick={remove}>删除案件</button>
          </>}
        </div>
      </div>
    </div>
  );
}

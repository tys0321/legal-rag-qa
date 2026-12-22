// 法律计算器

import { useEffect, useRef, useState } from "react";
import { calculatorValues, estimate, inputIssue } from "../utils/calculatorForm";
import { api } from "../api/client";
import type {
  CalculatorDetail,
  CalculatorRunResult,
  CalculatorSummary,
  MatterItem,
} from "../api/types";
import WorkHistory from "./WorkHistory";
import ExportButtons from "./ExportButtons";

interface Props {
  audience?: string;
  title?: string;
  roleMode?: "lawyer" | "judge" | "prosecutor";
  monthlyWage?: string;
  onCalculated?: () => void;
}

export default function CalculatorsPanel({ audience, title, roleMode, monthlyWage, onCalculated }: Props) {
  const [items, setItems] = useState<CalculatorSummary[]>([]);
  const [notice, setNotice] = useState("");
  const [selectedId, setSelectedId] = useState(monthlyWage ? "overtime_pay" : "");
  const [detail, setDetail] = useState<CalculatorDetail | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<CalculatorRunResult | null>(null);
  const [historyId, setHistoryId] = useState<number>();
  const resultPanel = useRef<HTMLDivElement>(null);
  const drafts = useRef<Record<string, Record<string, string>>>({});
  const [retry, setRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tick, setTick] = useState(0);
  const [matters, setMatters] = useState<MatterItem[]>([]);
  const [matterError, setMatterError] = useState(false);
  const [matterId, setMatterId] = useState<number | "">("");
  const [dueDate, setDueDate] = useState("");

  useEffect(() => {
    if (monthlyWage || selectedId) return;
    let ignore = false;
    setLoading(true);
    setErr("");
    api
      .listCalculators(audience)
      .then((res) => {
        if (ignore) return;
        setItems(res.items);
        setNotice(res.notice);
        setSelectedId(res.items[0]?.id || "");
        if (!res.items.length) setLoading(false);
      })
      .catch((e) => {
        if (ignore) return;
        setErr(e instanceof Error ? e.message : "加载失败");
        setLoading(false);
      });
    return () => { ignore = true; };
  }, [audience, monthlyWage, retry, selectedId]);

  useEffect(() => {
    if (!roleMode) return;
    let ignore = false;
    api.listMatters(roleMode).then(rows => { if (!ignore) setMatters(rows); })
      .catch(() => { if (!ignore) setMatterError(true); });
    return () => { ignore = true; };
  }, [roleMode]);

  useEffect(() => {
    if (!selectedId) return;
    let ignore = false;
    setLoading(true);
    setDetail(null);
    setErr("");
    setResult(null);
    setHistoryId(undefined);
    api
      .getCalculator(selectedId)
      .then((d) => {
        if (ignore) return;
        if (d.id !== selectedId) throw new Error("计算器加载不完整，请重试。");
        setDetail(d);
        setValues(calculatorValues(d, drafts.current[selectedId], monthlyWage));
      })
      .catch((e) => {
        if (ignore) return;
        setDetail(null);
        setErr(e instanceof Error ? e.message : "加载计算器失败");
      })
      .finally(() => { if (!ignore) setLoading(false); });
    return () => { ignore = true; };
  }, [selectedId, monthlyWage, retry]);

  const issues = detail?.fields.map(f => inputIssue(f, values[f.key] || "")).filter(Boolean) || [];
  const total = result && estimate(result);

  function edit(key: string, value: string) {
    const next = { ...values, [key]: value };
    drafts.current[selectedId] = next;
    setValues(next);
    setErr("");
    setResult(null);
    setHistoryId(undefined);
  }

  function showResult(value: CalculatorRunResult, id?: number) {
    if (!Number.isFinite(value.total) || !Array.isArray(value.lines)) throw new Error("估算记录不完整，请重新估算。");
    setResult(value);
    setHistoryId(id);
    setMatterId("");
    setDueDate("");
    requestAnimationFrame(() => resultPanel.current?.scrollIntoView({ block: "start" }));
  }

  const run = async () => {
    if (busy || loading || !detail || detail.id !== selectedId || issues.length) return;
    setBusy(true);
    setErr("");
    setResult(null);
    setHistoryId(undefined);
    try {
      const inputs: Record<string, string | number> = {};
      for (const [k, v] of Object.entries(values)) {
        const field = detail?.fields.find((f) => f.key === k);
        if (field?.type === "number" && v.trim() !== "") {
          inputs[k] = Number(v);
        } else {
          inputs[k] = v;
        }
      }
      const res = await api.runCalculator(selectedId, inputs);
      if (res.id !== selectedId) throw new Error("返回的计算类型不一致，请重新估算。");
      showResult(res);
      onCalculated?.();
      setTick((n) => n + 1);
    } catch (e) {
      setResult(null);
      setErr(e instanceof Error ? e.message : "计算失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lead-panel calculators-panel">
      <h2>{title || "法律计算器"}</h2>
      <p className="muted">
        {monthlyWage ? "请核对月工资并补充加班时间。" : "选择类型并填写带 * 的参数。"}点击「开始估算」查看结果，仅供参考。
      </p>
      {err && !detail && <p className="form-msg error" role="alert">{err}{" "}
        <button type="button" className="btn-ghost" onClick={() => setRetry(n => n + 1)}>重新加载</button>
      </p>}
      {!monthlyWage && <WorkHistory
        kind="calculator"
        tick={tick}
        activeId={historyId}
        disabled={loading || busy}
        onRemoved={id => { if (historyId && (!id || historyId === id)) { setResult(null); setHistoryId(undefined); } }}
        onOpen={(payload, meta) => showResult(payload as unknown as CalculatorRunResult, meta.id)}
      />}

      {monthlyWage ? null : items.length === 0 && !loading && !err ? (
        <p className="muted">暂无可用计算器</p>
      ) : (
        <div className="template-picker">
          {items.map((c) => (
            <button
              key={c.id}
              disabled={busy}
              type="button"
              className={`template-chip ${selectedId === c.id ? "active" : ""}`}
              onClick={() => setSelectedId(c.id)}
            >
              <span className="template-chip-name">{c.name}</span>
              <span className="template-chip-cat">{c.category}</span>
            </button>
          ))}
        </div>
      )}

      {loading && <p role="status">正在加载计算器…</p>}
      {detail?.id === selectedId && detail && (
        <div className="lawyer-form">
          <p className="muted">{detail.description}</p>
          {detail.fields.map((f) => (
            <label key={f.key}>
              {f.label}
              {f.required ? " *" : ""}
              {f.type === "select" ? (
                <select
                  value={values[f.key] || f.options[0] || ""}
                  disabled={busy}
                  onChange={(e) => edit(f.key, e.target.value)}
                >
                  {(f.options.length ? f.options : ["否", "是"]).map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type={f.key === "start_date" ? "date" : f.type === "number" ? "number" : "text"}
                  disabled={busy}
                  value={values[f.key] || ""}
                  onChange={(e) => edit(f.key, e.target.value)}
                  placeholder={f.placeholder || ""}
                  step="any"
                  min={0}
                />
              )}
            </label>
          ))}
          <button className="btn-primary" type="button" disabled={busy || !!issues.length} onClick={() => void run()}>
            {busy ? "计算中…" : "开始估算"}
          </button>
          {!!issues.length && <p className="muted" role="status">{issues[0]}</p>}
          {err && <p className="form-msg error" role="alert">{err}</p>}
        </div>
      )}

      {result && total && (
        <div className="opinion-result calc-result" ref={resultPanel}>
          {historyId && <p role="status">正在查看历史估算，未替换当前填写的参数。</p>}
          <div className="opinion-watermark">{result.notice || notice || "估算仅供参考"}</div>
          <div className="lead-meta">
            {result.name}
            {result.category ? ` · ${result.category}` : ""}
          </div>
          <div className="calc-total">
            <span className="calc-total-label">{total.label}</span>
            <span className="calc-total-value">{total.value}</span>
          </div>
          {result.formula && <p className="muted calc-formula">公式：{result.formula}</p>}
          <ul className="event-list calc-lines">
            {(result.lines || []).map((line, i) => (
              <li key={`${line.label}-${i}`}>
                <span className="event-type">{line.label}</span>
                <span>{line.value}</span>
              </li>
            ))}
          </ul>
          {result.warnings?.length > 0 && (
            <ul className="calc-warnings">
              {result.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          {roleMode && matterError && <p role="alert">无法读取案件列表，暂时不能写入期限。请稍后重新打开计算器。</p>}
          {roleMode && !matterError && (
            <div className="matter-inline-form calc-matter-bind">
              <select
                value={matterId === "" ? "" : String(matterId)}
                onChange={(e) => setMatterId(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">写入案件期限…</option>
                {matters.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title}
                  </option>
                ))}
              </select>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
              <button
                type="button"
                className="btn-gold"
                disabled={matterId === "" || busy}
                onClick={async () => {
                  if (matterId === "" || busy) return;
                  setBusy(true);
                  try {
                    await api.addMatterDeadline(Number(matterId), {
                      label: `${result.name}（估算 ${total.value}）`,
                      due_date: dueDate || null,
                      calc_key: result.id,
                    });
                    window.dispatchEvent(
                      new CustomEvent("app:toast", {
                        detail: { message: "已写入案件期限", type: "success" },
                      }),
                    );
                  } catch (e) {
                    window.dispatchEvent(
                      new CustomEvent("app:toast", {
                        detail: {
                          message: e instanceof Error ? e.message : "写入失败",
                          type: "error",
                        },
                      }),
                    );
                  } finally { setBusy(false); }
                }}
              >
                写入期限
              </button>
            </div>
          )}
          <ExportButtons
            title={result.name || "计算估算"}
            markdown={[
              `# ${result.name}`,
              "",
              `${total.label}：${total.value}`,
              result.formula ? `公式：${result.formula}` : "",
              "",
              ...result.lines.map((line) => `- ${line.label}：${line.value}`),
              ...(result.warnings || []).map(warning => `- ${warning}`),
              "",
              result.notice || notice || "估算仅供参考",
            ].join("\n")}
          />
        </div>
      )}
    </div>
  );
}

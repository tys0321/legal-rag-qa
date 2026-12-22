import { useState, type ReactNode } from "react";
import type { AnswerSection } from "../api/types";
import { ConsultIcon } from "./ConsultArt";
import ActionPlan from "./ActionPlan";
import PaymentRecordCheck from "./PaymentRecordCheck";
import type { RecordCheck } from "../utils/paymentRecord";
import "../styles/consultationResult.css";

type Props = {
  recordCheck?: RecordCheck;
  onReply?: (answer: string) => void;
  sections: AnswerSection[];
  scene?: string;
  citations?: ReactNode;
  onContinue?: () => void;
  renderText: (text: string) => ReactNode;
};

function MaterialChecklist({ items }: { items: string[] }) {
  const [checked, setChecked] = useState<boolean[]>([]);
  return (
    <div className="result-materials">
      <div className="result-checklist">
        {items.map((item, index) => (
          <label key={index}>
            <input type="checkbox" checked={!!checked[index]} onChange={() => setChecked(previous => {
              const next = [...previous];
              next[index] = !next[index];
              return next;
            })} />
            <span>{item}</span>
          </label>
        ))}
      </div>
      <p className="result-check-count" role="status">已备齐 {checked.filter(Boolean).length} / {items.length} 项 · 仅本次查看有效</p>
      <p>请自行保管原件，分享前遮盖个人信息。</p>
    </div>
  );
}

export default function ConsultationResult({ sections, scene, citations, onContinue, renderText, recordCheck, onReply }: Props) {
  const main = sections.filter((s) => s.kind === "guide" || s.kind === "analysis");
  const excerpts = sections.filter((s) => s.kind === "excerpt");
  const notes = sections.filter((s) => s.kind === "notice" || s.kind === "validity");
  const steps = sections.filter((s) => s.kind === "materials" && s.title === "可以先做的事");
  const materials = sections.filter((s) => s.kind === "materials" && s.title !== "可以先做的事");
  const questions = sections.filter((s) => s.kind === "follow_up");
  const limited = !main.length && !excerpts.length;

  const body = (items: AnswerSection[]) => items.map((s, i) => (
    <div className={"result-" + s.kind} key={i}>
      {s.title && <h3>{s.title}</h3>}
      {renderText(s.text)}
    </div>
  ));

  return (
    <article className="consult-result" aria-label="咨询结果">
      <header className="result-mast">
        <ConsultIcon name={limited ? "chat" : "scales"} size={20} />
        {recordCheck ? "核对社保缴费" : steps.length ? "接下来这样做" : limited ? (questions.length ? "再确认一件事" : "暂未核实依据") : main.length ? "本次咨询要点" : "法律依据"}
        {scene && <span>{scene}</span>}
      </header>
      {(!steps.length || recordCheck) && body(main)}
      {recordCheck && <PaymentRecordCheck check={recordCheck} onReply={onReply} />}
      {!recordCheck && steps.length > 0 && (
        <section className="result-group result-next-steps" aria-label="下一步行动">
          {steps.map((part, i) => <ActionPlan key={i + part.text} text={part.text} renderText={renderText} />)}
          {steps.some(s => s.text.includes("12377")) && (
            <nav className="result-action-links" aria-label="官方求助入口">
              <a href="https://www.12377.cn/jbxzxq/qqljbxzxq.html" target="_blank" rel="noopener noreferrer">打开 12377 网络侵权举报</a>
              <a href="https://www.12377.cn/h5/jbzn.html" target="_blank" rel="noopener noreferrer">查看举报指南</a>
            </nav>
          )}
          {scene === "劳动用工" && steps.some(s => s.text.includes("国家社会保险公共服务平台")) &&
            <a href="https://si.12333.gov.cn/" target="_blank" rel="noopener noreferrer">打开国家社会保险公共服务平台 ↗</a>}
        </section>
      )}
      {!!steps.length && !recordCheck && body(main)}
      {limited && !recordCheck && !questions.length && body(notes)}
      {!recordCheck && materials.length > 0 && (
        <section className="result-group">
          <h4><ConsultIcon name="matters" />材料建议</h4>
          {materials.map((part, i) => {
            const items = part.items;
            if (!Array.isArray(items) || items.length < 2 || part.title || part.source_refs.length ||
                !items.every(item => typeof item === "string" && item.trim())) {
              return <div key={i}>{body([part])}</div>;
            }
            // 新模板含有额外说明时原样展示，避免拆分清单丢失说明。
            const listing = items.slice(0, -1).join("、") + "和" + items[items.length - 1];
            return part.text === `可先整理${listing}。请自行保管原件，分享前遮盖个人信息。`
              ? <MaterialChecklist key={i + part.text} items={items} />
              : <div key={i}>{body([part])}</div>;
          })}
        </section>
      )}
      {(excerpts.length > 0 || citations) && (
        <section className={main.length ? "result-group" : "result-basis"}>
          {!!main.length && <h4><ConsultIcon name="cases" />法律依据</h4>}
          {excerpts.length > 0 && (main.length ? (
            <details className="result-quotes">
              <summary>查看条文摘录</summary>
              {body(excerpts)}
            </details>
          ) : body(excerpts))}
          {citations}
        </section>
      )}
      {!limited && !!notes.length && (
        <aside className="result-caution">
          <h4><ConsultIcon name="apply" size={16} />适用提示</h4>
          {body(notes)}
        </aside>
      )}
      {!recordCheck && questions.length > 0 && (
        <section className="result-follow">
          {!limited && <h4><ConsultIcon name="chat" />还需核对</h4>}
          {body(questions)}
          {onContinue && (
            <button type="button" onClick={onContinue}>
              补充情况 <ConsultIcon name="send" size={16} />
            </button>
          )}
        </section>
      )}
      {limited && !recordCheck && !!questions.length && <aside className="result-caution">{body(notes)}</aside>}
    </article>
  );
}

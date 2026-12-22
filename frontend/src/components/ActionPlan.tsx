import { useState, type ReactNode } from "react";

function ComplaintTemplate({ text }: { text: string }) {
  const [status, setStatus] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("已复制，请替换括号里的内容");
    } catch {
      setStatus("请长按下方文字复制");
    }
  }
  return (
    <div className="action-template">
      <div><strong>给平台的留言示例</strong><button type="button" onClick={copy}>复制文字</button></div>
      {status && <small role="status">{status}</small>}
      <p>{text}</p>
    </div>
  );
}

export default function ActionPlan({ text, renderText }: { text: string; renderText: (s: string) => ReactNode }) {
  const parts = text.trim().split(/\n\n+/);
  const template = parts[parts.length - 1]?.match(/^\*\*可复制给平台\*\*\n(.+)$/);
  if (template) parts.pop();
  return (
    <>
      <ol className="result-action-list">
        {parts.map((part, index) => {
          const step = part.match(/^\d+\. \*\*(.+?)\*\*\n([\s\S]+)$/);
          return <li className="result-action-card" key={index}>
            <span className="result-action-number" aria-hidden="true">{index + 1}</span>
            <div>
              {step && <h3>{step[1]}</h3>}
              {renderText(step ? step[2] : part)}
            </div>
          </li>;
        })}
      </ol>
      {template && <ComplaintTemplate text={template[1]} />}
    </>
  );
}

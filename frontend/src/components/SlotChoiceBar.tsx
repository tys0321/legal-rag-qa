// 槽位追问：ABCD 选项；D=其他情况时展开自由输入

import { useEffect, useRef, useState } from "react";
import type { SlotOption } from "../api/types";

interface Props {
  busy: boolean;
  prompt: string;
  options: SlotOption[];
  onChoose: (text: string) => void;
  onSkip?: () => void;
  inline?: boolean;
}

export default function SlotChoiceBar({ busy, prompt, options, onChoose, onSkip, inline }: Props) {
  const [otherMode, setOtherMode] = useState(false);
  const [otherText, setOtherText] = useState("");
  const taRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setOtherMode(false);
    setOtherText("");
  }, [prompt]);

  useEffect(() => {
    if (otherMode) taRef.current?.focus();
  }, [otherMode]);

  const pick = (opt: SlotOption) => {
    if (busy) return;
    if (opt.key === "D") {
      setOtherMode(true);
      return;
    }
    onChoose(`${opt.key}. ${opt.label}`);
  };

  const tooLong = Array.from(otherText.trim()).length > 2000;
  const submitOther = () => {
    const t = otherText.trim();
    if (!t || busy || tooLong) return;
    onChoose(t);
    setOtherText("");
    setOtherMode(false);
  };

  return (
    <div className="input-area slot-choice-area" role="group" aria-label={prompt}>
      {!inline && <p className="slot-prompt">{prompt}</p>}
      {!otherMode ? (
        <div className="slot-options">
          {options.map((opt) => (
            <button
              key={opt.key}
              type="button"
              className={`slot-opt ${opt.key === "D" ? "slot-opt-other" : ""}`}
              disabled={busy}
              onClick={() => pick(opt)}
            >
              <span className="slot-key">{opt.key}</span>
              <span className="slot-label">{opt.label}</span>
            </button>
          ))}
        </div>
      ) : (
        <div className="input-row">
          <textarea
            ref={taRef}
            rows={2}
            value={otherText}
            onChange={(e) => setOtherText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                submitOther();
              }
            }}
            placeholder="请简要描述其他情况…"
            disabled={busy}
          />
          <button
            className="btn-primary"
            type="button"
            disabled={busy || !otherText.trim() || tooLong}
            onClick={submitOther}
          >
            {busy ? "处理中…" : "发送"}
          </button>
          <button
            className="btn-ghost"
            type="button"
            disabled={busy}
            onClick={() => {
              setOtherMode(false);
              setOtherText("");
            }}
          >
            返回选项
          </button>
        </div>
      )}
      {tooLong && <p role="alert">请将补充内容缩短到 2000 字以内。</p>}
      {onSkip && (
        <p className="input-hint">
          <button type="button" className="linkish" disabled={busy} onClick={onSkip}>
            跳过补充，根据已有信息直接分析
          </button>
        </p>
      )}
    </div>
  );
}

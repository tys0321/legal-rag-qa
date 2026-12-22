// 输入栏：多行输入 + 发送，Enter 发送 / Shift+Enter 换行

import { useEffect, useRef, useState } from "react";
import { ConsultIcon } from "./ConsultArt";

interface Props {
  busy: boolean;
  onSend: (text: string) => void;
  initial?: boolean;
  scene?: string;
  visualPreview?: boolean;
  tools?: React.ReactNode;
  onScenes?: () => void;
  draft?: { current: string };
}

const EXAMPLES = [
  { scene: "劳动用工", icon: "labor", text: "公司拖欠两个月工资，我该怎么办？" },
  { scene: "房屋租赁", icon: "rent", text: "租约到期了，房东不退押金怎么办？" },
  { scene: "借款借贷", icon: "loan", text: "朋友借钱不还，只有聊天记录怎么办？" },
  { scene: "消费维权", icon: "shopping", text: "网购商品有质量问题，商家拒绝退款怎么办？" },
];

const LEGAL_EXAMPLES = [
  { scene: "劳动用工", icon: "labor", text: "公司欠薪两个月，申请仲裁要哪些证据？" },
  { scene: "房屋租赁", icon: "rent", text: "租约到期，房东扣了押金怎么追回？" },
  { scene: "借款借贷", icon: "loan", text: "借款人不还钱，只有转账记录能起诉吗？" },
  { scene: "消费维权", icon: "shopping", text: "网购商品有瑕疵，商家拒绝退款怎么办？" },
];

export default function InputBar({ busy, onSend, initial, scene, visualPreview, tools, onScenes, draft }: Props) {
  const legal = Boolean(onScenes);
  const examples = (legal ? LEGAL_EXAMPLES : EXAMPLES).filter(example => !scene || example.scene === scene);
  const [text, setValue] = useState(() => draft?.current ?? "");
  const setText = (value: string) => {
    if (draft) draft.current = value;
    setValue(value);
  };
  const taRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!legal && window.matchMedia("(pointer:fine)").matches) taRef.current?.focus();
    if (draft?.current) autoGrow();
  }, [legal, draft]);

  const submit = () => {
    const t = text.trim();
    if (!t || busy || Array.from(t).length > 2000) return;
    onSend(t);
    setText("");
    if (taRef.current) taRef.current.style.height = "auto";
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  const autoGrow = () => {
    const el = taRef.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = Math.min(el.scrollHeight, 140) + "px";
    }
  };

  return (
    <div className="input-area">
      <div className="input-row">
        {onScenes && <strong className="legal-prompt">你遇到了什么法律问题？</strong>}
        <textarea
          ref={taRef}
          rows={initial ? (onScenes ? 2 : 3) : 1}
          aria-label={initial ? "描述法律问题" : "继续提问"}
          disabled={busy}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            autoGrow();
          }}
          onKeyDown={onKeyDown}
          placeholder={onScenes
            ? "写下事情经过、已有证据和你的诉求…"
            : initial
            ? visualPreview ? "发生了什么？你希望怎么解决？" : "发生了什么？可以写下时间、涉及金额，以及你想解决的问题。"
            : "继续提问或补充情况…"}
        />
        {onScenes ? <span className="legal-privacy"><ConsultIcon name="apply" size={15} />云端分析，请隐去姓名和号码</span>
          : initial && <span className="consult-key">Enter 发送 · Shift + Enter 换行</span>}
        <button type="button" className="btn-primary" onClick={submit} disabled={busy || !text.trim() || Array.from(text.trim()).length > 2000}>
          {busy ? "处理中…" : initial ? "开始咨询" : "发送"}
          <ConsultIcon name="send" />
        </button>
      </div>
      {Array.from(text.trim()).length > 2000 && <p role="alert">单次咨询最多 2000 字，请分段发送。原文已保留。</p>}
      {!onScenes && <p className="input-hint">{visualPreview
        ? <><ConsultIcon name="apply" size={15} /> 云端 AI 处理，请隐去姓名、证件号码等隐私。</>
        : "内容将交由云端 AI 处理，请勿填写真实姓名、证件号码等敏感信息。"}</p>}
      {tools}
      {initial && (examples.length > 0 || onScenes) && (
        <section className="example-list">
          <div className="example-heading">
            <h3>{legal ? (examples.length ? "常见法律问题" : "咨询类别") : "常见问题"}</h3>
            {onScenes ? <button type="button" className="all-scenes" data-go="scenes" onClick={onScenes}>
              {scene ? "更换类别" : "全部类别"}<ConsultIcon name="send" size={16} />
            </button> : <span>点击填入，可修改后发送</span>}
          </div>
          <div className="suggestions">
          {examples.map(({ scene: category, icon, text: example }) => (
            <button key={category} type="button" className="chip" title="填入示例，可修改后发送"
              onClick={() => { setText(example); taRef.current?.focus(); }} disabled={busy}>
              <ConsultIcon name={icon} size={19} />
              <span>{visualPreview && <strong>{category}</strong>}{example}</span>
              <ConsultIcon name="insert" size={14} />
            </button>
          ))}
          </div>
        </section>
      )}
    </div>
  );
}

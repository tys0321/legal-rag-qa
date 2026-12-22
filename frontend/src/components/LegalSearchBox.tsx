import { useRef, useState } from "react";

const examples = {
  laws: ["劳动合同法 第三十条", "租房押金", "解除劳动合同", "民间借贷利息"],
  cases: ["拖欠工资 加班费", "房屋租赁 押金", "借款 转账记录", "网购 退货退款"],
};

interface Props {
  kind: keyof typeof examples;
  busy: boolean;
  onSearch: (query: string) => void;
}

export default function LegalSearchBox({ kind, busy, onSearch }: Props) {
  const [value, setValue] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const laws = kind === "laws";
  return (
    <>
      <form className="laws-search-bar" role="search" onSubmit={event => {
        event.preventDefault();
        if (!busy && value.trim()) onSearch(value.trim());
      }}>
        <input ref={input} value={value} onChange={e => setValue(e.target.value)}
          placeholder={laws ? "法规名称、条号或关键词" : "案情或争议关键词"}
          aria-label={laws ? "法规检索关键词" : "类案检索关键词"} enterKeyHint="search"
          onKeyDown={event => {
            if (event.key === "Enter" && event.nativeEvent.isComposing) event.preventDefault();
          }} />
        <button className="btn-primary" type="submit" disabled={busy || !value.trim()}>
          {busy ? "检索中…" : laws ? "检索" : "检索类案"}
        </button>
      </form>
      {!busy && !value && <section className="search-examples">
        <h3>试试这些关键词</h3>
        {examples[kind].map(example => <button className="btn-ghost" type="button" key={example}
          onClick={() => { setValue(example); input.current?.focus(); }}>{example}</button>)}
      </section>}
    </>
  );
}

// 单条消息气泡：用户/助手，含快慢路径徽标、引用来源与法条点击跳转

import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { ChatMessage, RelatedCase, Source } from "../api/types";
import { SourceDetail, SourceStatus } from "./SourceCard";
import { ConsultIcon } from "./ConsultArt";
import ConsultationResult from "./ConsultationResult";
import type { RecordCheck } from "../utils/paymentRecord";
import { answerSections } from "../utils/answerSections";

interface BubbleProps {
  onRetry?: () => void;
  message: ChatMessage;
  recordCheck?: RecordCheck;
  onReply?: (answer: string) => void;
  onContinue?: () => void;
  suppressRiskBanner?: boolean;
  onPublishLead?: (scene?: string) => void;
  onFeedback?: (messageId: number, rating: "useful" | "useless") => void;
}

function escHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function inlineMarkup(s: string): string {
  let t = escHtml(s);
  t = t.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const held: string[] = [];
  const hold = (html: string) => {
    held.push(html);
    return `\u0000H${held.length - 1}\u0000`;
  };
  // 《法名》第X条 成组可点（高亮保留）
  t = t.replace(
    /《([^《》]{1,80}?)》\s*(第\s*[零〇一二三四五六七八九十百千万0-9]+\s*条(?:\s*之\s*[零〇一二三四五六七八九十百千0-9]+)?)/g,
    (_m, law: string, art: string) =>
      hold(
        `<button type="button" class="hl-law cite-jump" data-cite-law="${law}" data-cite-article="${art}">《${law}》${art}</button>`,
      ),
  );
  t = t.replace(
    /《([^《》]{1,30}?法|[^《》]{1,30}?条例|[^《》]{1,30}?办法|[^《》]{1,30}?规定|[^《》]{1,30}?细则|[^《》]{1,30}?解释)》/g,
    (_m, law: string) =>
      hold(`<button type="button" class="hl-law cite-jump" data-cite-law="${law}">《${law}》</button>`),
  );
  t = t.replace(
    /(第\s*[零〇一二三四五六七八九十百千万0-9]+\s*条(?:\s*之\s*[零〇一二三四五六七八九十百千0-9]+)?)/g,
    (_m, art: string) =>
      hold(`<button type="button" class="hl-article cite-jump" data-cite-article="${art}">${art}</button>`),
  );
  // [1][2] 引用编号 → 跳到对应来源
  t = t.replace(/\[(\d+)\]/g, (_m, n: string) =>
    hold(`<button type="button" class="hl-cite cite-jump" data-cite-idx="${n}">[${n}]</button>`),
  );
  t = t.replace(/`(.+?)`/g, "<code>$1</code>");
  t = t.replace(/\u0000H(\d+)\u0000/g, (_m, i: string) => held[Number(i)] || "");
  return t;
}

function renderBlock(text: string): string {
  const lines = text.split("\n");
  const out: string[] = [];
  let para: string[] = [];
  let openNum: { title: string; sub: string[] } | null = null;

  const closeNum = () => {
    if (openNum) {
      const subHtml = openNum.sub.length
        ? `<div class="md-sub">${inlineMarkup(openNum.sub.join(" "))}</div>`
        : "";
      out.push(
        `<div class="md-num"><span class="md-num-badge">•</span><div class="md-num-content"><span class="md-num-title">${openNum.title}</span>${subHtml}</div></div>`,
      );
      openNum = null;
    }
  };

  const flushPara = () => {
    if (para.length) {
      out.push(`<p>${inlineMarkup(para.join(" "))}</p>`);
      para = [];
    }
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    if (!line.trim()) {
      closeNum();
      flushPara();
      continue;
    }
    const indentMatch = line.match(/^(\s{2,}|\t)\s*(.+)$/);
    if (indentMatch && openNum) {
      openNum.sub.push(indentMatch[2]);
      continue;
    }
    const numMatch = line.match(/^(\s*)(\d+)[.、．]\s+(.*)$/);
    if (numMatch) {
      closeNum();
      flushPara();
      openNum = { title: inlineMarkup(numMatch[3]), sub: [] };
      continue;
    }
    const dashMatch = line.match(/^(\s*)[-•·]\s+(.*)$/);
    if (dashMatch) {
      closeNum();
      flushPara();
      out.push(
        `<div class="md-num"><span class="md-num-badge">•</span><div class="md-num-content">${inlineMarkup(dashMatch[2])}</div></div>`,
      );
      continue;
    }
    const boldMatch = line.match(/^\*{1,2}(.+?)\*{1,2}\s*$/);
    if (boldMatch && line.trim().length <= 40) {
      closeNum();
      flushPara();
      out.push(`<div class="md-section">${inlineMarkup(boldMatch[1])}</div>`);
      continue;
    }
    closeNum();
    para.push(line.trim());
  }
  closeNum();
  flushPara();
  return out.join("");
}

function articleKey(value: string): string {
  return value.replace(/\s/g, "").replace(/[零〇一二三四五六七八九十百千]+/g, (num) => {
    const units: Record<string, number> = { 十: 10, 百: 100, 千: 1000 };
    let total = 0;
    let digit = 0;
    for (const c of num.replace(/〇/g, "零")) {
      if (units[c]) {
        total += (digit || 1) * units[c];
        digit = 0;
      } else {
        digit = "零一二三四五六七八九".indexOf(c);
      }
    }
    return String(total + digit);
  });
}

function matchSourceIndex(sources: Source[], law?: string | null, article?: string | null): number {
  if (!law && !article) return -1;
  const titleKey = (name: string) => name.replace(/[\s《》]/g, "")
    .replace(/^中华人民共和国/, "").replace(/[（(]\d{4}[^()（）]*[）)]$/, "");
  const matches = sources.map((s, index) => ({ s, index })).filter(({ s }) => {
    if (law && titleKey(s.title) !== titleKey(law)) return false;
    if (!article) return true;
    const location = (s.article || s.text)?.match(/^\s*第\s*[零〇一二三四五六七八九十百千0-9]+\s*条(?:\s*之\s*[零〇一二三四五六七八九十百千0-9]+)?/)?.[0];
    return !!location && articleKey(location) === articleKey(article);
  });
  // 重复条号或同一法律的多个版本需要用户自行确认。
  return matches.length === 1 ? matches[0].index : -1;
}

export default function MessageBubble({
  message, onPublishLead, onFeedback, onContinue, suppressRiskBanner, recordCheck, onReply, onRetry,
}: BubbleProps) {
  const [expanded, setExpanded] = useState(false);
  const [focusIdx, setFocusIdx] = useState<number | null>(null);
  const [fbBusy, setFbBusy] = useState(false);
  const [localFb, setLocalFb] = useState<"useful" | "useless" | null>(message.feedback ?? null);
  const sourcesRef = useRef<HTMLDivElement>(null);

  const sources = message.sources ?? [];
  const sections = answerSections(message);
  const showingSources = !!sections || expanded;

  const focusSource = (index: number) => {
    const el = sourcesRef.current?.querySelector<HTMLDetailsElement>(`[data-src-idx="${index}"]`);
    if (el) {
      el.open = true;
      el.querySelector("summary")?.focus({ preventScroll: true });
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };
  useEffect(() => {
    if (showingSources && focusIdx != null) focusSource(focusIdx);
  }, [showingSources, focusIdx]);

  const openSourceIdx = (idx: number) => {
    if (showingSources && focusIdx === idx) focusSource(idx);
    setFocusIdx(idx);
    setExpanded(true);
  };

  const jumpToCite = (law?: string | null, article?: string | null, citeIdx?: string | null) => {
    const index = citeIdx ? Number(citeIdx) - 1 : matchSourceIndex(sources, law, article);
    if (Number.isInteger(index) && index >= 0 && index < sources.length) {
      openSourceIdx(index);
      return;
    }
    setFocusIdx(null);
    setExpanded(sources.length > 0);
    const message = sources.length
      ? "无法唯一定位此处引用，请核对下方来源。"
      : "未保留此处的原始来源，可前往法规检索单独查询。";
    window.dispatchEvent(new CustomEvent("app:toast", { detail: { message, type: "warn" } }));
  };

  const onBodyClick = (e: React.MouseEvent) => {
    const t = (e.target as HTMLElement).closest(".cite-jump") as HTMLElement | null;
    if (!t) return;
    e.preventDefault();
    void jumpToCite(
      t.getAttribute("data-cite-law"),
      t.getAttribute("data-cite-article"),
      t.getAttribute("data-cite-idx"),
    );
  };

  const submitFeedback = async (rating: "useful" | "useless") => {
    if (!message.messageId || fbBusy) return;
    setFbBusy(true);
    try {
      await api.sendFeedback(message.messageId, rating);
      setLocalFb(rating);
      onFeedback?.(message.messageId, rating);
      window.dispatchEvent(
        new CustomEvent("app:toast", {
          detail: { message: rating === "useful" ? "已标记有用" : "已标记无用", type: "success" },
        }),
      );
    } catch (err) {
      window.dispatchEvent(
        new CustomEvent("app:toast", {
          detail: { message: err instanceof Error ? err.message : "反馈失败", type: "error" },
        }),
      );
    } finally {
      setFbBusy(false);
    }
  };

  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="avatar"><ConsultIcon name="person" /></div>
        <div className="bubble">{message.content}</div>
      </div>
    );
  }

  const modeLabel =
    message.mode === "fast"
      ? "常识回答"
      : message.mode === "slot"
        ? "补充案情"
        : message.mode === "risk_block"
          ? "风险提示"
          : sources.length ? "附引用来源" : "未附引用来源";

  const citations = sources.length ? (
    <div ref={sourcesRef}>
      <SourceList sources={sources} focusIdx={focusIdx} />
    </div>
  ) : null;
  const renderText = (text: string) => (
    <div onClick={onBodyClick} dangerouslySetInnerHTML={{ __html: renderBlock(text) }} />
  );
  return (
    <div className={sections ? "msg ai result-message" : "msg ai"}>
      <div className="avatar"><ConsultIcon name="scales" /></div>
      <div className="bubble">
        {message.error ? (
          <div role="alert">
            <span className="err-text">{message.content}</span>
            {onRetry && <button type="button" className="btn-ghost" onClick={onRetry}>重试上次发送</button>}
          </div>
        ) : (
          <>
            {sections && message.riskBanner && !suppressRiskBanner && (
              <div className="risk-banner danger inline" role="note">{message.riskBanner}</div>
            )}
            {sections ? (
              <ConsultationResult sections={sections} scene={message.scene} citations={citations}
                recordCheck={recordCheck} onReply={onReply}
                renderText={renderText} onContinue={onContinue} />
            ) : renderText(message.content)}
            {message.mode !== "slot" && (
              <p className="answer-disclaimer">
                AI 生成内容仅供参考，不构成正式法律意见。
              </p>
            )}
            {!sections && (message.mode || sources.length > 0) && (
              <div className="meta">
                <span className={`badge ${message.mode ?? "slow"}`}>{modeLabel}</span>
                {message.scene && <span className="badge scene">{message.scene}</span>}
                {sources.length > 0 && (
                  <button className="src-btn" type="button" onClick={() => setExpanded((v) => !v)}>
                    {expanded ? "收起引用来源" : `查看 ${sources.length} 个引用来源`}
                  </button>
                )}
              </div>
            )}
            {message.forceLawyerCta && onPublishLead && (
              <div className="cta-row">
                <button
                  type="button"
                  className="cta-lawyer"
                  onClick={() => onPublishLead?.(message.scene)}
                >
                  找律师
                </button>
              </div>
            )}
            {!sections && expanded && citations}
            {message.relatedCases && message.relatedCases.length > 0 && (
              <RelatedCases cases={message.relatedCases} />
            )}
            {message.messageId && message.mode !== "slot" && !message.waitingForSlot && (
              <div className="fb-row">
                <span className="fb-label">这条回答</span>
                <button
                  type="button"
                  className={`fb-btn ${localFb === "useful" ? "active" : ""}`}
                  disabled={fbBusy}
                  onClick={() => void submitFeedback("useful")}
                >
                  有用
                </button>
                <button
                  type="button"
                  className={`fb-btn ${localFb === "useless" ? "active" : ""}`}
                  disabled={fbBusy}
                  onClick={() => void submitFeedback("useless")}
                >
                  无用
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function SourceList({ sources, focusIdx }: { sources: Source[]; focusIdx: number | null }) {
  return (
    <div className="inline-sources">
      <div className="src-title">引用来源</div>
      {sources.map((s, i) => (
        <details
          className={`src-item ${focusIdx === i ? "src-focus" : ""}`}
          key={s.id + i}
          data-src-idx={i}
          open={focusIdx === i ? true : undefined}
        >
          <summary>
            <span className="src-num">{i + 1}</span>
            <span className="src-loc">
              {s.title}
              {s.article ? `（${s.article}）` : ""}
            </span>
            {s.match === "article" && <span className="src-tag">条款匹配</span>}
            <SourceStatus source={s} />
          </summary>
          <div className="src-body">
            <SourceDetail source={s} />
            <p>{s.text}</p>
            <p className="src-meta">
              相关度 {s.score} · {s.category}
              {s.page ? ` · 第${s.page}页` : ""}
            </p>
          </div>
        </details>
      ))}
    </div>
  );
}

function RelatedCases({ cases }: { cases: RelatedCase[] }) {
  return (
    <details className="related-cases">
      <summary className="src-title">其他参考材料（{cases.length}）</summary>
      {cases.map((c) => (
        <details className="src-item" key={c.id}>
          <summary>
            <span className="src-loc">{c.title}</span>
            <span className="src-tag">{c.category}</span>
          </summary>
          <div className="src-body">
            <p>{c.text.slice(0, 300)}</p>
            <p className="src-meta">相关度 {c.score}</p>
          </div>
        </details>
      ))}
    </details>
  );
}

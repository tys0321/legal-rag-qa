import { useLayoutEffect, useRef } from "react";
import type { ChatMessage } from "../api/types";

/** 长回答从阅读起点开始，短回答尽量连同上一条提问、下方操作一起展示。 */
export function useAnswerScroll<T extends HTMLElement>(messages: ChatMessage[], busy: boolean, visible = true) {
  const thread = useRef<T>(null);
  const latest = messages[messages.length - 1];

  useLayoutEffect(() => {
    const el = thread.current;
    if (!visible || !el || !latest) return;
    const last = el.querySelectorAll<HTMLElement>(":scope > .msg").item(messages.length - 1);
    if (!last || busy || latest.role !== "assistant") {
      el.scrollTop = el.scrollHeight;
      return;
    }
    // 只滚动对话区，以免移动端把顶部风险提示或底部输入栏移出视口。
    const top = last.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop;
    el.scrollTop = Math.max(0, top - 16);
  }, [latest, messages.length, busy, visible]);

  return thread;
}

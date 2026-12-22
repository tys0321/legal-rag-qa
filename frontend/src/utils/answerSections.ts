import type { AnswerSection, ChatMessage } from "../api/types";

const kinds = new Set(["guide", "analysis", "materials", "excerpt", "follow_up", "notice", "validity"]);

/** 非标准分段一律回退旧正文，不截断未知段落，也不推断新的法律结论。 */
export function answerSections(message: ChatMessage): AnswerSection[] | null {
  const sections = message.answerSections;
  if (message.role !== "assistant" || message.mode !== "slow" || message.error ||
      !Array.isArray(sections) || sections.length === 0) return null;

  const count = message.sources?.length ?? 0;
  for (const item of sections) {
    if (!item || !kinds.has(item.kind) || typeof item.text !== "string" || !item.text.trim() ||
        (item.title != null && typeof item.title !== "string") || !Array.isArray(item.source_refs)) return null;
    const refs = [...new Set(Array.from(item.text.matchAll(/\[(\d+)\]/g), (m) => Number(m[1])))];
    if (item.source_refs.length !== refs.length ||
        item.source_refs.some((r, i) => !Number.isInteger(r) || r < 1 || r > count || refs[i] !== r)) return null;
    if (["guide", "analysis", "excerpt"].includes(item.kind) && !refs.length) return null;
  }
  return sections;
}

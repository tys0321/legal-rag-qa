import type { FollowUpQuestion, MatterArtifact, UserMatterData } from "../api/types";
import { consultationText } from "./redact.ts";

export function isFollowUp(entry: MatterArtifact): entry is MatterArtifact & {
  payload: FollowUpQuestion & { answer: string };
} {
  const { key, source, prompt, answer } = entry.payload;
  return entry.kind === "followup" && entry.ref_record_id == null &&
    typeof key === "string" && !!key.trim() &&
    (source === "report" || source === "case" || source === "material") &&
    typeof prompt === "string" && !!prompt.trim() && typeof answer === "string" && !!answer.trim();
}

/** 不从报告、待办或自动识别的日期推断事实。仅拼入用户选中的本案内容。 */
export function composeAnalysis(
  caseId: number,
  meta: UserMatterData,
  entries: MatterArtifact[],
  selected: number[],
  eventIndices: number[],
): string {
  const sections = [consultationText(meta.summary, meta.claims)];
  const events = (meta.events ?? []).filter((_, i) => eventIndices.includes(i))
    .sort((a, b) => a.day.localeCompare(b.day));
  if (events.length) {
    sections.push(["时间线（本人记录）", ...events.map(e => e.day + " " + e.label)].join("\n"));
  }
  const ids = new Set(selected);
  const chosen = entries.filter(e => e.matter_id === caseId && e.ref_record_id == null && ids.has(e.id));
  // 同一问题后补的更正应排在原回答之后。
  chosen.filter(isFollowUp).sort((a, b) => a.id - b.id).forEach(({ payload }, i) => {
    sections.push(`补充问答 ${i + 1}\n问题（仅供理解，非事实）：${payload.prompt}\n本人回答：${payload.answer}`);
  });
  let count = 0;
  for (const entry of chosen) {
    if (entry.kind === "evidence" && typeof entry.payload.text === "string" && entry.payload.text.trim()) {
      sections.push(`材料摘录 ${++count}\n${entry.payload.text}`);
    }
  }
  return sections.filter(Boolean).join("\n\n");
}

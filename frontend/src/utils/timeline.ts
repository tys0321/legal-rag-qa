import type { MatterArtifact, UserMatterData } from "../api/types";

export type EventKind = "summary" | "evidence" | "task" | "manual";
export interface TimelineRow {
  day: string;
  kind: EventKind;
  source: string;
  text: string;
  index: number;
  done?: boolean;
}

// Keep calendar days independent of browser time zones. No relative dates or inferred years.
const fullDay = /(?<!\d)(\d{4})(?:\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})(?!\d)(?:\s*[日号])?|([./-])(\d{1,2})\4(\d{1,2})(?!\d))/g;
const dateHint = /\d{4}\s*年|\d{4}([./-])\d{1,2}\1|\d{1,2}\s*月|(?:上周|下周|昨天|今天|明天)|\d{1,4}\s*(?:日|天)后/;

function dayOf(match: RegExpMatchArray): string {
  const year = match[1];
  const month = (match[2] || match[5]).padStart(2, "0");
  const day = (match[3] || match[6]).padStart(2, "0");
  const iso = [year, month, day].join("-");
  const parsed = new Date(iso + "T00:00:00Z");
  return year !== "0000" && Number.isFinite(+parsed) && parsed.toISOString().startsWith(iso) ? iso : "";
}

export function buildTimeline(meta: UserMatterData, entries: MatterArtifact[], caseId: number): TimelineRow[] {
  const rows: TimelineRow[] = [];
  function collect(kind: "summary" | "evidence", source: string, text: string, index: number) {
    const seen = new Set<string>();
    let missing = "";
    for (const part of text.split(/[。！？；;\r\n]+/)) {
      const line = part.trim();
      if (!line) continue;
      const matches = [...line.matchAll(fullDay)];
      if (dateHint.test(line.replace(fullDay, ""))) missing ||= line;
      for (const match of matches) {
        const day = dayOf(match);
        if (!day) { missing ||= line; continue; }
        // Keep the original context. Several dates and amounts may share one sentence.
        const offset = match.index ?? 0;
        const start = Math.max(0, offset - 56);
        const end = Math.min(line.length, offset + match[0].length + 100);
        const excerpt = (start ? "…" : "") + line.slice(start, end) + (end < line.length ? "…" : "");
        const key = day + excerpt;
        if (seen.has(key)) continue;
        seen.add(key);
        rows.push({ kind, source, text: excerpt, day, index });
      }
    }
    if (!seen.size || missing) {
      const snippet = (missing || text).trim();
      const excerpt = snippet.length > 100 ? snippet.slice(0, 100) + "…" : snippet;
      rows.push({ kind, source, text: excerpt || "未识别到完整有效的日期", day: "", index });
    }
  }
  if (meta.summary.trim()) collect("summary", "案情摘要", meta.summary, 0);
  for (const item of entries) {
    if (item.matter_id === caseId && item.kind === "evidence" && typeof item.payload.text === "string") {
      collect("evidence", item.title, item.payload.text, item.id);
    }
  }
  meta.todos.forEach((t, index) => rows.push({
    day: t.due_date || "", kind: "task", source: t.done ? "已完成" : "待办", text: t.label, done: t.done, index,
  }));
  meta.events?.forEach((e, index) => rows.push({
    day: e.day, kind: "manual", source: "手动记录", text: e.label, index,
  }));
  return rows.sort((a, b) => {
    if (!a.day || !b.day) return Number(!a.day) - Number(!b.day);
    return a.day.localeCompare(b.day);
  });
}

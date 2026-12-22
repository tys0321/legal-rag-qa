import type { CaseEntry, MatterItem, UserMatterData } from "../api/types";

export function calendarDay(now = Date.now(), offset = 0) {
  // Match the server's UTC+8 calendar, including across month and year boundaries.
  return new Date(now + (8 + offset * 24) * 3600000).toISOString().slice(0, 10);
}

export type ListField = "todos" | "materials";
export type OpenEntry = { item: MatterItem; entry: CaseEntry; index: number };

export function caseOverview(cases: MatterItem[], now = Date.now()) {
  const today = calendarDay(now);
  const nextWeek = calendarDay(now, 7);
  const open = cases.filter(c => c.role_mode === "user" && c.status === "open");
  const tasks: OpenEntry[] = [];
  let materialCount = 0, ready = 0;
  for (const item of open) {
    const { todos = [], materials = [] } = item.meta as Partial<UserMatterData>;
    materialCount += materials.length;
    ready += materials.filter(m => m.done).length;
    todos.forEach((entry, index) => {
      if (!entry.done) tasks.push({ item, entry, index });
    });
  }
  const day = (t: OpenEntry) => t.entry.due_date || "9999-99-99";
  tasks.sort((a, b) => day(a).localeCompare(day(b)));
  return {
    today, tasks, ready, materialCount, openCount: open.length,
    overdue: tasks.filter(t => day(t) < today).length,
    upcoming: tasks.filter(t => day(t) <= nextWeek),
  };
}

export function checkedList(item: MatterItem, key: ListField, index: number, original: CaseEntry, done: boolean) {
  const values = (item.meta as Partial<UserMatterData>)[key] ?? [];
  const current = values[index];
  if (item.role_mode !== "user" || item.status !== "open" || !current || current.label !== original.label ||
      (current.due_date ?? "") !== (original.due_date ?? "") || current.done !== original.done) {
    throw new Error("这份清单已发生变化，请刷新后再操作。");
  }
  return values.map((v, i) => i === index ? { ...v, done } : v);
}

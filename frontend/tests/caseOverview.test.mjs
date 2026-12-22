import test from "node:test";
import assert from "node:assert/strict";
import { calendarDay, caseOverview, checkedList } from "../src/utils/caseOverview.ts";

const instant = Date.parse("2025-12-31T16:02:00Z");
const task = (label, due_date, done = false) => ({ label, due_date, done });
const matter = (id, todos, status = "open", role_mode = "user") => ({
  id, status, role_mode, meta: { todos, materials: [task("合同", null, true), task("收据")] },
});
const first = matter(1, [task("未排期"), task("一周后", "2026-01-08"), task("今天", "2026-01-01")]);

test("按北京时间切换日期，跨年时包含第七天，排除以后日期", () => {
  assert.equal(calendarDay(instant), "2026-01-01");
  assert.equal(calendarDay(instant - 180000), "2025-12-31");
  const result = caseOverview([first, matter(2, [task("已过", "2025-12-30"), task("下周", "2026-01-09")])], instant);
  assert.equal(result.overdue, 1);
  assert.deepEqual(result.upcoming.map(t => [t.item.id, t.index]), [[2, 0], [1, 2], [1, 1]]);
  assert.equal(result.tasks.at(-1).entry.label, "未排期");
});

test("已完成、已关闭、专业案件与无清单的旧案件", () => {
  const past = [task("昨天", "2025-12-31")];
  const r = caseOverview([matter(1, [task("已完成", "2025-12-30", true)]),
    matter(2, past, "closed"), matter(3, past, "open", "judge"),
    { id: 4, status: "open", role_mode: "user", meta: {} }], instant);
  assert.deepEqual([r.openCount, r.overdue, r.tasks.length, r.materialCount, r.ready], [2, 0, 0, 2, 1]);
});

test("按原清单位置标记和撤销，同名待办不互相影响，不修改旧记录", () => {
  const m = matter(2, [task("核对", "2026-04-08"), task("核对", "2026-05-01")]);
  const list = checkedList(m, "todos", 1, m.meta.todos[1], true);
  assert.deepEqual(list.map(t => t.done), [false, true]);
  assert.equal(m.meta.todos[1].done, false);
  assert.deepEqual(checkedList(matter(2, list), "todos", 1, list[1], false), m.meta.todos);
});

test("清单被其他页面修改或案件已关闭时拒绝快捷勾选", () => {
  for (const change of [{label:"不同任务"}, {done:true}, {due_date:"2026-01-07"}]) {
    assert.throws(() => checkedList(first, "todos", 1, {...first.meta.todos[1], ...change}, true));
  }
  assert.throws(() => checkedList({...first, status:"closed"}, "todos", 0, first.meta.todos[0], true));
});

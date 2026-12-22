import test from "node:test";
import assert from "node:assert/strict";
import { buildTimeline } from "../src/utils/timeline.ts";

const meta = { summary: "2026-10-2 收到邮件", todos: [], claims: "2029年10月1日前处理" };
const evidence = (id, text) => ({
  id, matter_id: 7, kind: "evidence", title: "材料" + id, created_at: "2027-01-01",
  payload: { text, dates: ["2021-01-01"], amounts: ["9000元"] },
});

test("按材料中的日期排序，同日不同来源与金额分别保留", () => {
  const rows = buildTimeline(meta, [
    evidence(1, "2026年2月28日 180元。2025/12/30 签收"),
    evidence(2, "2026.2.28 收到200元。2026.2.28 收到200元"),
  ], 7);
  assert.deepEqual(rows.map(r => r.day), ["2025-12-30", "2026-02-28", "2026-02-28", "2026-10-02"]);
  assert.deepEqual(rows.slice(1, 3).map(r => r.source), ["材料1", "材料2"]);
  assert.match(rows[1].text, /180元/);
  assert.match(rows[2].text, /200元/);
  assert.ok(!JSON.stringify(rows).includes("9000元"));
});

test("无效日期与相对时间不推算，补充事件和用户计划独立保存", () => {
  const rows = buildTimeline({
    summary: "2025-02-29签收，2026-13-32提交，三月初回复",
    events: [{ label: "手写事件", day: "2024-02-29" }],
    todos: [{ label: "核对", due_date: "2026-01-01", done: true }, { label: "补齐", done: false }],
  }, [evidence(1, "上周五收到，10月2日核对"), evidence(2, "签约后30日回复")], 7);
  assert.deepEqual(rows.map(r => r.day), ["2024-02-29", "2026-01-01", "", "", "", ""]);
  assert.equal(rows[0].kind, "manual");
  assert.ok(rows[1].done);
});

test("忽略旧识别结果、其他案件和报告中的日期，删除后重新整理", () => {
  const items = [evidence(1, "已删去日期"), { ...evidence(2, "2025年6月1日"), matter_id: 8 },
    { ...evidence(3, "2026年1月1日"), kind: "opinion" }];
  assert.deepEqual(buildTimeline(meta, items, 7).map(r => r.day), ["2026-10-02", ""]);
  assert.deepEqual(buildTimeline(meta, [], 7).map(r => r.day), ["2026-10-02"]);
});

test("一条原文内出现多个日期时保留上下文，不从号码中切出日期", () => {
  const summary = "2024年1月20日到2024年1月31日。编号 02024-01-300";
  const dates = buildTimeline({ ...meta, summary }, [], 7).filter(r => r.day);
  assert.deepEqual(dates.map(r => r.day), ["2024-01-20", "2024-01-31"]);
  assert.ok(dates.every(r => r.text.includes("到")));
});

test("带小数的金额不产生额外的待定日期，存在相对日期时保留对应原文", () => {
  const summary = "2026年3月1日到账8000.00元。";
  assert.deepEqual(buildTimeline({ ...meta, summary }, [], 7).map(r => r.day), ["2026-03-01"]);
  const rows = buildTimeline({ ...meta, summary: summary + "上周五收到确认书。" }, [], 7);
  assert.equal(rows[1].day, "");
  assert.equal(rows[1].text, "上周五收到确认书");
});

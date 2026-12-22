import test from "node:test";
import assert from "node:assert/strict";
import { caseReports, compareReports } from "../src/utils/reportReview.ts";

const entry = (id, payload = {}) => ({ id, matter_id: 7, kind: "opinion", payload });
const changes = (a, b) => compareReports(entry(4, a), entry(9, b)).filter(r => r.changed).map(r => r.title);

test("只取本人当前案件的独立报告，同一分钟按保存顺序排序，保留原列表", () => {
  const rows = [entry(3), { ...entry(12), matter_id: 1 }, { ...entry(21), ref_record_id: 30 },
    { ...entry(4), kind: "evidence" }, entry(5), entry(22, null)];
  assert.deepEqual(caseReports(7, rows).map(r => r.id), [5, 3]);
  assert.equal(rows[0].id, 3);
  assert.deepEqual(caseReports(9, rows), []);
});

test("对比按字段呈现，不把旧报告缺项、换行格式和空问题误报为变化", () => {
  assert.deepEqual(changes({ facts: "甲\r\n乙", gaps: null, sources: null },
    { facts: "甲\n乙 ", questions: [false, " "], gaps: {}, sources: [] }), []);
  assert.deepEqual(changes({ actions: "核对流水", analysis: "待查" },
    { actions: "核对到账月份", analysis: "待查", questions: ["是否有流水？"], risk_level: "L1" }),
    ["下一步", "报告追问", "风险提示"]);
});

test("同名引用检查正文和效力信息，不把相关度变动算作正文变化", () => {
  const ref = { title: "模拟来源", article: "第一条", text: "示例", score: 0.2 };
  const old = { sources: [ref] };
  assert.deepEqual(changes(old, { sources: [{ ...ref, text: "修订" }] }), ["引用来源"]);
  assert.deepEqual(changes(old, { sources: [{ ...ref, effective_status: "已修订" }] }), ["引用来源"]);
  assert.deepEqual(changes(old, { sources: [{ ...ref, score: 0.6 }] }), []);
  assert.deepEqual(changes(old, { sources: [null, ref] }), ["引用来源"]);
});

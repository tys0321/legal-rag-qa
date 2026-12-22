import test from "node:test";
import assert from "node:assert/strict";
import { composeAnalysis, isFollowUp } from "../src/utils/analysisPreview.ts";

const meta = {
  summary: "公司未发工资", claims: "希望补发",
  events: [
    { day: "2026-04-02", label: "再次沟通" },
    { day: "2026-03-01", label: "第一次沟通" },
    { day: "2026-03-06", label: "未选记录" },
  ],
  todos: [{ label: "待整理银行流水" }],
};
const answer = {
  id: 4, matter_id: 1, kind: "followup",
  payload: { key: "q1", source: "report", prompt: "到账了吗？", answer: "仍未到账" },
};
const evidence = { id: 3, matter_id: 1, kind: "evidence", title: "私人文件名", payload: { text: "工资表" } };
const base = "案情摘要\n公司未发工资\n\n我的诉求\n希望补发";

test("默认预览不带问答、时间线、待办或材料", () => {
  assert.equal(composeAnalysis(1, meta, [answer, evidence], [], []), base);
  assert.equal(composeAnalysis(1, { summary: "", claims: "" }, [], [], []), "");
});

test("选中的手工事件按日期、回答按保存顺序排列，问题与陈述分开", () => {
  const correction = { ...answer, id: 6, payload: { ...answer.payload, answer: "今天已收到部分工资" } };
  const preview = composeAnalysis(1, meta, [correction, answer, evidence], [6, 4, 3], [0, 1]);
  assert.equal(preview, [
    base,
    "时间线（本人记录）\n2026-03-01 第一次沟通\n2026-04-02 再次沟通",
    "补充问答 1\n问题（仅供理解，非事实）：到账了吗？\n本人回答：仍未到账",
    "补充问答 2\n问题（仅供理解，非事实）：到账了吗？\n本人回答：今天已收到部分工资",
    "材料摘录 1\n工资表",
  ].join("\n\n"));
  assert.equal(meta.events[0].label, "再次沟通");
});

test("忽略跨案、已删除、外部关联、报告及格式错误的记录", () => {
  const invalid = [
    { ...answer, id: 11, ref_record_id: 8 },
    { ...answer, id: 12, kind: "opinion" },
    { ...answer, id: 13, payload: { ...answer.payload, answer: " " } },
    { ...answer, id: 14, payload: { ...answer.payload, source: "other" } },
  ];
  assert.ok(invalid.every(entry => !isFollowUp(entry)));
  const entries = [...invalid, { ...answer, matter_id: 2 }, { ...evidence, matter_id: 2 }];
  assert.equal(composeAnalysis(1, meta, entries, [3, 4, 11, 12, 13, 14, 15], [99]), base);
});

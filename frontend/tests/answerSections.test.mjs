import { after, test } from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { answerSections } from "../src/utils/answerSections.ts";

const sections = [
  { kind: "guide", title: "争议焦点", text: "核对书面约定[2]。", source_refs: [2] },
  { kind: "materials", text: "可先整理清单。", source_refs: [] },
  { kind: "excerpt", text: "第一条 留存凭证[1]。", source_refs: [1] },
  { kind: "excerpt", text: "第二条 核对记录[2]；再次登记[2]。", source_refs: [2] },
  { kind: "notice", text: "请核对适用条件。", source_refs: [] },
  { kind: "follow_up", text: "双方是否有记录？", source_refs: [] },
  { kind: "validity", text: "请核对适用版本。", source_refs: [] },
];
const msg = {
  id: "a", role: "assistant", mode: "slow", content: "原始回答", scene: "虚构交接",
  answerSections: sections,
  sources: ["第一条", "第二条"].map((article, i) => ({
    id: String(i), title: "示例规定", article, text: "示例正文", score: 1, category: "模拟",
  })),
};

test("无分段的旧消息、非慢路径、失败或异常分段均使用原始回答", () => {
  for (const mode of ["fast", "risk_block", "slot", undefined]) {
    assert.equal(answerSections({ ...msg, mode }), null);
  }
  assert.equal(answerSections({ ...msg, error: true }), null);
  for (const value of [null, undefined, [], "text", [null], [{}], [{ ...sections[1], kind: "other" }],
    [{ ...sections[0], source_refs: [1] }], [{ ...sections[1], title: [] }],
    [{ ...sections[0], text: "摘录[3]", source_refs: [3] }]]) {
    assert.equal(answerSections({ ...msg, answerSections: value }), null);
  }
  assert.equal(answerSections(msg), sections);
});

// 通过项目原有 Vite SSR 管道编译真实 TSX，不启动监听服务器。
const vite = await createServer({ server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true, include: [] }, appType: "custom" });
after(() => vite.close());
const { default: Bubble } = await vite.ssrLoadModule("/src/components/MessageBubble.tsx");
const html = (message, onContinue) => renderToStaticMarkup(createElement(Bubble, { message, onContinue }));

test("呈现要点、两段原文、来源顺序、材料、提示、追问和免责声明", () => {
  const page = html(msg, () => {});
  assert.doesNotMatch(page, /原始回答/);
  for (const label of ["争议焦点", "法律依据", "材料建议", "可先整理清单", "还需核对",
    "请核对适用条件", "请核对适用版本", "补充情况", "效力待核实", "不构成正式法律意见"]) {
    assert.ok(page.includes(label), label);
  }
  assert.equal(page.match(/class="result-excerpt"/g)?.length, 2);
  assert.deepEqual([...page.matchAll(/data-cite-idx="(\d+)"/g)].map(m => m[1]), ["2", "1", "2", "2"]);
  assert.deepEqual([...page.matchAll(/data-src-idx="(\d+)"/g)].map(m => m[1]), ["0", "1"]);
  assert.doesNotMatch(html(msg), /补充情况/);
});

test("仅完整的材料清单按项勾选，额外说明和旧格式不被丢弃", () => {
  const text = "可先整理交接单和签收单。请自行保管原件，分享前遮盖个人信息。";
  const render = part => html({ ...msg, answerSections: [sections[0], { ...sections[1], text, ...part }] });
  const items = ["交接单", "签收单"];
  assert.equal(render({ items }).match(/type="checkbox"/g)?.length, 2);
  assert.match(render({ items, text: text + "额外说明" }), /额外说明/);
  assert.doesNotMatch(render({ items: ["其他资料", null] }), /type="checkbox"/);
});

test("依据不足仅显示补充提示，无虚构结论或法律依据", () => {
  const page = html({ ...msg, sources: [], answerSections: [sections[4], sections[5]] });
  assert.match(page, /再确认一件事/);
  assert.match(page, /双方是否有记录/);
  assert.doesNotMatch(page, /法律依据|材料建议|本次咨询要点/);
});

test("无提示的摘录直接可读，旧回答保留正文和原来的来源入口", () => {
  const excerpt = html({ ...msg, answerSections: [sections[2], sections[3]] });
  assert.match(excerpt, /留存凭证/);
  assert.doesNotMatch(excerpt, /查看条文摘录/);
  const fallback = html({ ...msg, answerSections: [] });
  assert.match(fallback, /原始回答/);
  assert.match(fallback, /查看 2 个引用来源/);
});

test("段落标题与正文中的标签以文本显示", () => {
  const page = html({ ...msg, answerSections: [
    { ...sections[0], title: "<script>0</script>", text: "<img src=x />[2]" },
  ] });
  assert.doesNotMatch(page, /<script>|<img/);
  assert.match(page, /&lt;script&gt;/);
  assert.match(page, /&lt;img/);
});

test("已显示全局风险提示时不重复展示，历史结构化答案单独保留", () => {
  const message = { ...msg, riskBanner: "请尽快核对相关风险" };
  assert.match(html(message), /请尽快核对相关风险/);
  assert.doesNotMatch(renderToStaticMarkup(createElement(Bubble, {
    message, suppressRiskBanner: true,
  })), /请尽快核对相关风险/);
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { api, tokenStore } from "../src/api/client.ts";
import { canPrintTemplate, findTemplates, groupFields, templateFieldError } from "../src/utils/templateLibrary.ts";

const fields = [
  { key: "name", label: "申请人", group: "当事人", required: true },
  { key: "date", label: "日期", group: "落款", required: true },
  { key: "phone", label: "联系电话", group: "当事人", required: false },
  { key: "copies", label: "份数", group: "落款", required: true },
];
const values = { name: "王", date: "2024年2月29日", phone: "010-88888888-123", copies: "1" };
const detail = { id: "application", printable: true, fields };
const doc = { id: detail.id, print_text: "正文", missing_required: [] };

test("文书搜索支持用途、分类和多个关键词，分组保持字段顺序", () => {
  const list = [
    { name: "民事起诉状", category: "诉讼", description: "公民提起民事诉讼" },
    { name: "催款函", category: "函件", description: "个人催款" },
  ];
  assert.deepEqual(findTemplates(list, " 公民  起诉 ", "诉讼"), [list[0]]);
  assert.deepEqual(findTemplates(list, "催款", "诉讼"), []);
  assert.deepEqual(findTemplates(list, "", ""), list);
  assert.deepEqual(groupFields(fields), [["当事人", [fields[0], fields[2]]], ["落款", [fields[1], fields[3]]]]);
  assert.equal(groupFields([{ key: "legacy" }])[0][0], "填写文书");
});

test("打印接受单字、正整数、闰日、手机和含区号及分机的座机", () => {
  for (const phone of ["", "13800138000", "010-88888888", "0571-8888888-123", "（021）88888888转123"]) {
    assert.equal(templateFieldError(fields[2], phone), "");
  }
  for (const date of ["2024年2月29日", "2024-02-29", "2024/2/29"]) {
    assert.equal(templateFieldError(fields[1], date), "");
  }
  assert.ok(templateFieldError({ key: "deadline", label: "最后日期" }, "2026-02-29"));
  assert.equal(templateFieldError({ key: "merchant_contact", label: "联系方式" }, "客服工号 001"), "");
  for (const [index, value] of [[0, "  "], [1, "2025-02-29"], [1, "2024/13/1"], [2, "1234"], [3, "0"], [3, "1.2"], [3, "1000"]]) {
    assert.ok(templateFieldError(fields[index], value));
  }
  assert.equal(canPrintTemplate(detail, doc, values, false, true), true);
});

test("打印需要同一模板的可打印正文和核对确认，拦截示例、缺项及旧草稿", () => {
  assert.equal(canPrintTemplate(detail, doc, values, true, true), false);
  assert.equal(canPrintTemplate(detail, doc, values, false, false), false);
  assert.equal(canPrintTemplate(detail, doc, { ...values, copies: "" }, false, true), false);
  assert.equal(canPrintTemplate({ ...detail, printable: false }, doc, values, false, true), false);
  for (const changes of [{ id: "other" }, { print_text: "" }, { missing_required: ["date"] }]) {
    assert.equal(canPrintTemplate(detail, { ...doc, ...changes }, values, false, true), false);
  }
});

test("预览不保存，空白表不传表单，核对后的打印请求携带鉴权和文件格式", async t => {
  const calls = [];
  const files = [];
  t.mock.method(tokenStore, "get", () => "test");
  t.mock.method(globalThis, "fetch", async (path, init) => {
    assert.equal(init.headers.Authorization, "Bearer test");
    calls.push([init.method || "GET", path, init.body && JSON.parse(init.body)]);
    if (path.includes("blank?") || path.endsWith("/print")) return new Response(new Blob(["document"]));
    return Response.json(doc);
  });
  globalThis.document = {
    body: { appendChild() {} },
    createElement: () => ({ click() { files.push(this.download); }, remove() {} }),
  };
  globalThis.window = { setTimeout(fn) { fn(); } };
  t.after(() => {
    delete globalThis.window;
    delete globalThis.document;
  });
  await api.previewTemplate(detail.id, values);
  await api.blankTemplate(detail.id, "申请书");
  await api.printTemplate(detail.id, "申请书", values, "pdf");
  await api.fillTemplate(detail.id, values);
  assert.deepEqual(calls, [
    ["POST", "/api/templates/application/preview", { fields: values }],
    ["GET", "/api/templates/application/blank?format=docx", undefined],
    ["POST", "/api/templates/application/print", { fields: values, confirmed: true, format: "pdf" }],
    ["POST", "/api/templates/application", { fields: values }],
  ]);
  assert.deepEqual(files, ["申请书（空白）.docx", "申请书.pdf"]);
});

test("空文件或被页面替代的响应不能作为文书下载", async t => {
  t.mock.method(tokenStore, "get", () => null);
  const replies = [new Response(""), new Response("not a PDF", { headers: { "Content-Type": "text/html" } })];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  await assert.rejects(api.blankTemplate(detail.id, "申请书"), /有效的文书文件/);
  await assert.rejects(api.printTemplate(detail.id, "申请书", values, "pdf"), /有效的文书文件/);
});

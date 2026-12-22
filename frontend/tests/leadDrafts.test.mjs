import test from "node:test";
import assert from "node:assert/strict";
import { api, ApiError, tokenStore } from "../src/api/client.ts";

const fields = { title: "租房押金", scene: "房屋租赁", summary: "尚未退回押金", region: "上海市" };
const publish = { ...fields, contact: "demo-user", publish: true, allow_push: true, firm_visible: true };

function capture(t, respond = () => Response.json({ id: 7 })) {
  const calls = [];
  t.mock.method(tokenStore, "get", () => null);
  t.mock.method(globalThis, "fetch", async (path, { method, body }) => {
    calls.push([method, path, body && JSON.parse(body)]);
    return respond();
  });
  return calls;
}

test("即使传入完整发布表单，新建与修改草稿也只发送四个正文字段", async t => {
  const calls = capture(t);
  const draft = await api.createLeadDraft(publish);
  await api.updateLeadDraft(draft.id, publish);
  assert.deepEqual(calls, [
    ["POST", "/api/leads/drafts", fields],
    ["PUT", "/api/leads/7/draft", fields],
  ]);
});

test("发布和删除使用指定草稿编号，只有发布发送本次授权", async t => {
  const calls = capture(t);
  await api.publishLeadDraft(7, publish);
  await api.deleteLeadDraft(8);
  assert.deepEqual(calls, [
    ["POST", "/api/leads/7/publish", publish],
    ["DELETE", "/api/leads/8/draft", undefined],
  ]);
});

test("服务端字段校验失败时，提示不回显校验对象或原始内容", async t => {
  capture(t, () => Response.json({ detail: [{ input: publish.contact }] }, { status: 422 }));
  const alerts = [];
  globalThis.window = { dispatchEvent: event => alerts.push(event.detail.message) };
  t.after(() => { delete globalThis.window; });
  await assert.rejects(api.publishLeadDraft(7, publish), err =>
    err instanceof ApiError && err.status === 422 && err.message === alerts[0]);
  assert.equal(typeof alerts[0], "string");
  assert.ok(!alerts[0].includes(publish.contact));
});

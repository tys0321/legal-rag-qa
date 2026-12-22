import test from "node:test";
import assert from "node:assert/strict";
import { adminNavigation } from "../src/components/admin/navigation.ts";
import { paginate } from "../src/components/admin/paginate.ts";

const access = (...permissions) => ({ is_root: false, permissions, catalog: [] });

test("无授权和权限尚未返回时都不展示业务面板", () => {
  for (const value of [null, access()]) {
    const nav = adminNavigation(value, "users", "status");
    assert.equal(nav.visibleNav.length, 0);
    assert.equal(nav.nav, undefined);
    assert.equal(nav.opsSub, undefined);
  }
});

test("仅备份或日志权限时直接打开获准的运维页", () => {
  for (const role of ["backups", "logs"]) {
    const nav = adminNavigation(access(role), "overview", "status");
    assert.equal(nav.nav, "ops");
    assert.equal(nav.opsSub, role);
    assert.equal(nav.can("status"), false);
    assert.equal(nav.visibleNav.length, 1);
  }
});

test("撤销当前权限后切换到首个可用页面，根管理员保留当前选择", () => {
  const limited = adminNavigation(access("feedbacks", "users"), "overview", "backups");
  assert.equal(limited.nav, "users");
  assert.deepEqual(limited.visibleNav.map(item => item.id), ["users", "feedbacks"]);
  const root = adminNavigation({ ...access(), is_root: true }, "ops", "logs");
  assert.equal(root.visibleNav.length, 6);
  assert.equal(root.nav, "ops");
  assert.equal(root.opsSub, "logs");
});

test("删除最后一页数据后，分页显示仍指向有效页", () => {
  assert.deepEqual(paginate([1, 2], 2, 2), { safePage: 1, pageCount: 1, slice: [1, 2] });
  assert.equal(paginate([], 0, 10).safePage, 1);
});

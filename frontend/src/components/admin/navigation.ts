import type { AdminAccess } from "../../api/types";

export type AdminNav =
  | "overview"
  | "lawyers"
  | "users"
  | "kb"
  | "feedbacks"
  | "ops";
export type OpsSub = "status" | "backups" | "logs";

const NAV: { id: AdminNav; label: string; icon: string; perm?: string; desc: string }[] = [
  { id: "overview", perm: "stats", label: "运营总览", icon: "▣", desc: "数据看板 · 趋势与分布" },
  { id: "lawyers", label: "职业认证", icon: "⚖", perm: "lawyers", desc: "审核律师/法官/检察官材料" },
  { id: "users", label: "用户与权限", icon: "◎", perm: "users", desc: "账号管理与管理员授权" },
  { id: "kb", label: "知识库", icon: "☰", perm: "kb", desc: "法规入库、检索片段维护" },
  { id: "feedbacks", label: "问答反馈", icon: "◈", perm: "feedbacks", desc: "用户对回答的评价与抽检" },
  { id: "ops", label: "系统运维", icon: "⚙", desc: "状态 · 备份 · 操作日志" },
];

const OPS: OpsSub[] = ["status", "backups", "logs"];

export function allowed(access: AdminAccess | null, key: string) {
  return !!access && (access.is_root || access.permissions.includes(key));
}

export function adminNavigation(access: AdminAccess | null, selected: AdminNav, selectedOps: OpsSub) {
  const can = (key: string) => allowed(access, key);
  const opsSub = can(selectedOps) ? selectedOps : OPS.find(can);
  const visibleNav = NAV.filter(item => item.perm ? can(item.perm) : !!opsSub);
  const pageMeta = visibleNav.find(item => item.id === selected) ?? visibleNav[0];
  return { can, visibleNav, pageMeta, nav: pageMeta?.id, opsSub };
}

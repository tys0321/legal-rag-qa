import { useEffect, useMemo, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { api } from "../../api/client";
import type { AdminUserItem, AdminAccess } from "../../api/types";
import { paginate } from "./paginate";

type PermMenu = { user: AdminUserItem; picked: string[] };

interface Props {
  users: AdminUserItem[];
  access: AdminAccess;
  refresh: () => Promise<void>;
  setError: (message: string | null) => void;
}

export default function UsersPanel({ users, access, refresh, setError }: Props) {
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<
    "all" | "admin" | "user" | "lawyer" | "judge" | "prosecutor"
  >("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [menu, setMenu] = useState<PermMenu | null>(null);
  const roleMix = useMemo(() => {
    const mix = { user: 0, lawyer: 0, judge: 0, prosecutor: 0, admin: 0 };
    for (const u of users) {
      if (u.role === "lawyer") mix.lawyer += 1;
      else if (u.role === "judge") mix.judge += 1;
      else if (u.role === "prosecutor") mix.prosecutor += 1;
      else if (u.role === "admin") mix.admin += 1;
      else mix.user += 1;
    }
    return mix;
  }, [users]);

  useEffect(() => {
    if (!menu) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenu(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menu]);

  const setRole = async (user: AdminUserItem, role: string, permissions: string[] = []) => {
    try {
      await api.adminSetRole(user.id, role, permissions);
      setMenu(null);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败");
    }
  };

  const revokeAdmin = async (user: AdminUserItem) => {
    if (!confirm(`确定撤销「${user.username}」的管理员？撤销后需重新登录，且不再能进后台。`)) return;
    await setRole(user, "user");
  };

  const openPermMenu = (event: MouseEvent, user: AdminUserItem) => {
    if (!access?.is_root || user.is_root) return;
    event.preventDefault();
    event.stopPropagation();
    const catalog = access.catalog.map((c) => c.key);
    const current = (user.permissions || []).filter((k) => catalog.includes(k));
    setMenu({
      user,
      picked: current.length ? current : catalog.slice(0, 1),
    });
  };

  const removeUser = async (user: AdminUserItem) => {
    if (!confirm(`确定删除用户「${user.username}」？其所有会话与消息将一并删除。`)) return;
    try {
      await api.adminDeleteUser(user.id);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败");
    }
  };

  const q = search.trim().toLowerCase();
  const filteredUsers = users.filter((u) => {
    if (roleFilter !== "all" && u.role !== roleFilter) return false;
    if (!q) return true;
    return (
      u.username.toLowerCase().includes(q) || String(u.id).includes(q) || u.role.includes(q)
    );
  });
  const { pageCount, safePage, slice: pagedUsers } = paginate(filteredUsers, page, pageSize);

  const exportUsersCsv = () => {
    const header = ["id", "username", "role", "sessions", "messages", "created_at"];
    const rows = filteredUsers.map((u) =>
      [u.id, u.username, u.role, u.session_count, u.message_count, u.created_at]
        .map((c) => `"${String(c).replace(/"/g, '""')}"`)
        .join(","),
    );
    const blob = new Blob([[header.join(","), ...rows].join("\n")], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `users-${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <div className="admin-section ac-section-flush">
        {access?.is_root && (
          <p className="bk-hint">
            点「设管理员」或「权限」可勾选后台板块；也可右键用户行打开同一弹窗。
          </p>
        )}
        <div className="ac-role-mix">
          <span>普通用户 {roleMix.user}</span>
          <span>律师 {roleMix.lawyer}</span>
          <span>法官 {roleMix.judge}</span>
          <span>检察官 {roleMix.prosecutor}</span>
          <span>管理员 {roleMix.admin}</span>
          <button
            type="button"
            className="ac-btn-ghost"
            disabled={filteredUsers.length === 0}
            onClick={exportUsersCsv}
          >
            导出当前列表 CSV
          </button>
        </div>
        <div className="au-toolbar">
          <input
            className="au-search"
            placeholder="搜索用户名 / ID / 角色…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <div className="au-filters">
            {(
              [
                ["all", "全部"],
                ["admin", "管理员"],
                ["user", "普通用户"],
                ["lawyer", "律师"],
                ["judge", "法官"],
                ["prosecutor", "检察官"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`au-chip ${roleFilter === key ? "active" : ""}`}
                onClick={() => {
                  setRoleFilter(key);
                  setPage(1);
                }}
              >
                {label}
              </button>
            ))}
            <select
              className="au-page-size"
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value));
                setPage(1);
              }}
              aria-label="每页条数"
            >
              <option value={10}>每页 10</option>
              <option value={20}>每页 20</option>
              <option value={50}>每页 50</option>
            </select>
          </div>
        </div>
        <div className="admin-users compact">
          {filteredUsers.length === 0 && (
            <div className="bk-empty">{users.length === 0 ? "暂无用户" : "无匹配结果"}</div>
          )}
          {pagedUsers.map((u) => (
            <div
              className="admin-user compact"
              key={u.id}
              onContextMenu={(e) => openPermMenu(e, u)}
            >
              <div className="au-info">
                <span className="au-name">
                  <span className="au-id">#{u.id}</span>
                  {u.username}
                  {u.is_root && <span className="admin-badge">根管理员</span>}
                  {u.role === "admin" && !u.is_root && (
                    <span className="admin-badge">管理员</span>
                  )}
                  {u.role === "lawyer" && <span className="admin-badge muted">律师</span>}
                  {u.role === "judge" && <span className="admin-badge muted">法官</span>}
                  {u.role === "prosecutor" && (
                    <span className="admin-badge muted">检察官</span>
                  )}
                </span>
                <span className="au-meta">
                  {u.session_count} 会话 · {u.message_count} 消息 · {u.created_at}
                </span>
                {u.role === "admin" && !u.is_root && (
                  <span className="perm-tags">
                    {(u.permissions || []).map((key) => (
                      <span className="perm-tag" key={key}>
                        {access?.catalog.find((c) => c.key === key)?.label || key}
                      </span>
                    ))}
                  </span>
                )}
              </div>
              <div className="au-actions">
                {u.is_root ? (
                  <span className="au-meta">不可改</span>
                ) : access?.is_root && u.role === "admin" ? (
                  <>
                    <button
                      type="button"
                      className="btn-sm"
                      onClick={(e) => openPermMenu(e, u)}
                    >
                      权限
                    </button>
                    <button
                      type="button"
                      className="btn-sm btn-danger"
                      onClick={() => void revokeAdmin(u)}
                    >
                      撤销
                    </button>
                  </>
                ) : (
                  <>
                    {u.role !== "admin" && access?.is_root && (
                      <button
                        type="button"
                        className="btn-sm"
                        onClick={(e) => openPermMenu(e, u)}
                      >
                        设管理员
                      </button>
                    )}
                    {u.role !== "admin" && (
                      <button
                        type="button"
                        className="btn-sm btn-danger"
                        onClick={() => void removeUser(u)}
                      >
                        删除
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
        {filteredUsers.length > 0 && (
          <div className="au-pager">
            <button
              type="button"
              className="btn-sm"
              disabled={safePage <= 1}
              onClick={() => setPage(safePage - 1)}
            >
              上一页
            </button>
            <span className="au-pager-info">
              第 {safePage} / {pageCount} 页 · 共 {filteredUsers.length} 人
            </span>
            <button
              type="button"
              className="btn-sm"
              disabled={safePage >= pageCount}
              onClick={() => setPage(safePage + 1)}
            >
              下一页
            </button>
          </div>
        )}
      </div>
      {menu &&
        access?.is_root &&
        createPortal(
          <div
            className="perm-modal-backdrop"
            role="presentation"
            onClick={() => setMenu(null)}
          >
            <div
              className="perm-modal"
              role="dialog"
              aria-modal="true"
              aria-labelledby="perm-modal-title"
              onClick={(e) => e.stopPropagation()}
            >
              <h4 id="perm-modal-title">
                {menu.user.role === "admin"
                  ? `调整「${menu.user.username}」的权限`
                  : `设「${menu.user.username}」为管理员`}
              </h4>
              <p className="bk-hint">请至少勾选一项可管理的后台板块。</p>
              <div className="perm-modal-list">
                {access.catalog.map((item) => (
                  <label key={item.key}>
                    <input
                      type="checkbox"
                      checked={menu.picked.includes(item.key)}
                      onChange={(e) =>
                        setMenu((cur) =>
                          cur
                            ? {
                                ...cur,
                                picked: e.target.checked
                                  ? [...cur.picked, item.key]
                                  : cur.picked.filter((k) => k !== item.key),
                              }
                            : cur,
                        )
                      }
                    />
                    {item.label}
                  </label>
                ))}
              </div>
              <div className="ctx-actions">
                <button
                  type="button"
                  className="btn-sm"
                  onClick={() => void setRole(menu.user, "admin", menu.picked)}
                >
                  {menu.user.role === "admin" ? "保存权限" : "设为管理员"}
                </button>
                {menu.user.role === "admin" && (
                  <button
                    type="button"
                    className="btn-sm btn-danger"
                    onClick={() => void revokeAdmin(menu.user)}
                  >
                    撤销管理员
                  </button>
                )}
                <button type="button" className="btn-sm" onClick={() => setMenu(null)}>
                  关闭
                </button>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}

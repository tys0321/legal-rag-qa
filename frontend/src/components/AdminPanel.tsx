// 控制台只负责权限导航与跨页刷新，各页面管理自己的交互状态。
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { AdminAccess, AdminUserItem, DashboardData, FeedbackItem, LawyerProfile, SystemStatus } from "../api/types";
import AdminDashboard from "./AdminDashboard";
import BackupPanel from "./admin/BackupPanel";
import FeedbackPanel from "./admin/FeedbackPanel";
import KnowledgeBasePanel from "./admin/KnowledgeBasePanel";
import LawyersPanel from "./admin/LawyersPanel";
import LogsPanel from "./admin/LogsPanel";
import UsersPanel from "./admin/UsersPanel";
import { adminNavigation, allowed, type AdminNav, type OpsSub } from "./admin/navigation";
import "../styles/admin.css";

type LawyerSub = "pending" | "approved";

interface AdminPanelProps {
  username?: string;
  onLogout?: () => void;
}

export default function AdminPanel({ username = "", onLogout }: AdminPanelProps) {
  const [selected, setNav] = useState<AdminNav>("overview");
  const [lawyerSub, setLawyerSub] = useState<LawyerSub>("pending");
  const [selectedOps, setOpsSub] = useState<OpsSub>("status");
  const [access, setAccess] = useState<AdminAccess | null>(null);
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [dashDays, setDashDays] = useState(14);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [pendingLawyers, setPendingLawyers] = useState<LawyerProfile[]>([]);
  const [approvedLawyers, setApprovedLawyers] = useState<LawyerProfile[]>([]);
  const [feedbacks, setFeedbacks] = useState<FeedbackItem[]>([]);
  const [fbStats, setFbStats] = useState({ total: 0, useful: 0, useless: 0 });
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [lastSynced, setLastSynced] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const requestId = useRef(0);

  const { can, visibleNav, pageMeta, nav, opsSub } = adminNavigation(access, selected, selectedOps);

  const refresh = useCallback(async () => {
    setError(null);
    const id = ++requestId.current;
    setRefreshing(true);
    try {
      const acc = await api.adminAccess();
      if (id !== requestId.current) return;
      const failures: string[] = [];
      async function section<T>(key: string, label: string, fetch: () => Promise<T>) {
        if (!allowed(acc, key)) return null;
        try {
          return await fetch();
        } catch {
          failures.push(label);
          return null;
        }
      }
      const [u, dash, st, lw, ap, fb] = await Promise.all([
        section("users", "用户", () => api.adminUsers()),
        section("stats", "统计", () => api.adminDashboard(dashDays)),
        section("status", "系统状态", () => api.adminStatus()),
        section("lawyers", "待审核资料", () => api.adminLawyerPending()),
        section("lawyers", "已通过资料", () => api.adminLawyerApproved()),
        section("feedbacks", "问答反馈", () => api.adminFeedbacks(80)),
      ]);
      if (id !== requestId.current) return;
      setAccess(acc);
      setUsers(u?.users ?? []);
      setDashboard(dash);
      setStatus(st);
      setPendingLawyers(lw?.items ?? []);
      setApprovedLawyers(ap?.items ?? []);
      setFeedbacks(fb?.items ?? []);
      setFbStats({ total: fb?.total ?? 0, useful: fb?.useful ?? 0, useless: fb?.useless ?? 0 });
      if (failures.length) setError(failures.join("、") + "加载失败，请重试");
      setRevision(n => n + 1);
      setLastSynced(
        new Date().toLocaleTimeString("zh-CN", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        }),
      );
    } catch (err) {
      if (id !== requestId.current) return;
      setAccess(null);
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      if (id === requestId.current) setRefreshing(false);
    }
  }, [dashDays]);

  useEffect(() => {
    void refresh();
    return () => { requestId.current++; };
  }, [refresh]);

  return (
    <div className="admin-console">
      <aside className="ac-nav">
        <div className="ac-brand">
          <div className="ac-brand-mark">法</div>
          <div>
            <div className="ac-brand-title">运营控制台</div>
            <div className="ac-brand-sub">
              {access?.is_root ? "根管理员" : "管理员"}
              {username ? ` · ${username}` : ""}
            </div>
          </div>
        </div>
        <nav className="ac-nav-list" aria-label="后台模块">
          {visibleNav.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`ac-nav-item ${nav === item.id ? "active" : ""}`}
              onClick={() => setNav(item.id)}
            >
              <span className="ac-nav-ico" aria-hidden>
                {item.icon}
              </span>
              <span className="ac-nav-label">{item.label}</span>
              {item.id === "lawyers" && pendingLawyers.length > 0 && (
                <span className="ac-nav-badge">{pendingLawyers.length}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="ac-nav-foot">
          {lastSynced && <div className="ac-sync">最近同步 {lastSynced}</div>}
          <button
            type="button"
            className="ac-btn-refresh"
            disabled={refreshing}
            onClick={() => void refresh()}
          >
            {refreshing ? "同步中…" : "刷新数据"}
          </button>
          {onLogout && (
            <button type="button" className="ac-btn-logout" onClick={onLogout}>
              退出登录
            </button>
          )}
        </div>
      </aside>

      <div className="ac-main">
        <header className="ac-top">
          <div>
            <h2>{pageMeta?.label || "控制台"}</h2>
            <p>{pageMeta?.desc}</p>
          </div>
          <div className="ac-top-right">
            {nav === "lawyers" && can("lawyers") && (
              <div className="ac-subtabs">
                <button
                  type="button"
                  className={lawyerSub === "pending" ? "active" : ""}
                  onClick={() => setLawyerSub("pending")}
                >
                  待审 {pendingLawyers.length}
                </button>
                <button
                  type="button"
                  className={lawyerSub === "approved" ? "active" : ""}
                  onClick={() => setLawyerSub("approved")}
                >
                  已通过 {approvedLawyers.length}
                </button>
              </div>
            )}
            {nav === "ops" && (
              <div className="ac-subtabs">
                {can("status") && (
                  <button
                    type="button"
                    className={opsSub === "status" ? "active" : ""}
                    onClick={() => setOpsSub("status")}
                  >
                    系统状态
                  </button>
                )}
                {can("backups") && (
                  <button
                    type="button"
                    className={opsSub === "backups" ? "active" : ""}
                    onClick={() => setOpsSub("backups")}
                  >
                    数据备份
                  </button>
                )}
                {can("logs") && (
                  <button
                    type="button"
                    className={opsSub === "logs" ? "active" : ""}
                    onClick={() => setOpsSub("logs")}
                  >
                    操作日志
                  </button>
                )}
              </div>
            )}
            <button
              type="button"
              className="ac-top-refresh"
              disabled={refreshing}
              onClick={() => void refresh()}
            >
              {refreshing ? "同步中" : "同步"}
            </button>
          </div>
        </header>

        {error && <div className="ac-error" role="alert">{error}</div>}

        <div className="ac-body">
          {!access && refreshing && <p role="status">正在核对管理权限…</p>}
          {access && !visibleNav.length && <p className="bk-empty">当前账号尚未分配后台权限。</p>}
          {nav === "overview" && can("stats") && (
            dashboard ? (
              <AdminDashboard
                data={dashboard}
                days={dashDays}
                onDaysChange={setDashDays}
                onGoto={(id) => {
                  if (!visibleNav.some(item => item.id === id)) {
                    setError("当前账号没有该模块权限");
                    return;
                  }
                  if (id === "lawyers") setLawyerSub("pending");
                  if (id === "ops") setOpsSub("status");
                  setNav(id);
                }}
              />
            ) : refreshing && <p role="status">看板数据加载中…</p>
          )}
          {nav === "lawyers" && can("lawyers") && (
            <LawyersPanel lawyerSub={lawyerSub} pendingLawyers={pendingLawyers}
              approvedLawyers={approvedLawyers} refresh={refresh} setError={setError} />
          )}
          {nav === "users" && access && can("users") && (
            <UsersPanel users={users} access={access} refresh={refresh} setError={setError} />
          )}
          {nav === "kb" && can("kb") && <KnowledgeBasePanel revision={revision} />}
          {nav === "feedbacks" && can("feedbacks") && (
            <FeedbackPanel feedbacks={feedbacks} fbStats={fbStats} setError={setError} />
          )}
          {nav === "ops" && (
            <>
              {opsSub === "status" && can("status") && status && (
                <div className="admin-section ac-section-flush">
                  <div className="admin-status ac-status-rich">
                    <div>
                      <span>对话模型</span>
                      {status.chat_model}
                    </div>
                    <div>
                      <span>嵌入模型</span>
                      {status.embedding_model}（{status.embedding_dim} 维）
                    </div>
                    <div>
                      <span>OCR</span>
                      <em className={status.ocr_enabled ? "ok" : "off"}>
                        {status.ocr_enabled ? "已启用" : "已关闭"}
                      </em>
                    </div>
                    <div>
                      <span>法规时效</span>
                      <em className={status.effective_status_enabled ? "ok" : "off"}>
                        {status.effective_status_enabled ? "已启用" : "已关闭"}
                      </em>
                    </div>
                    <div>
                      <span>向量库</span>
                      {status.vector_store}
                    </div>
                    <div>
                      <span>知识库源</span>
                      {status.kb_source}
                    </div>
                  </div>
                </div>
              )}
              {opsSub === "backups" && can("backups") && <BackupPanel revision={revision} />}
              {opsSub === "logs" && can("logs") && <LogsPanel revision={revision} />}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

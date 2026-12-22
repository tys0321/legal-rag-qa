// 左侧常驻侧边栏：问答（新对话+历史）在上，其他功能在下

import { Fragment, useState } from "react";
import { api } from "../api/client";
import type { SessionItem } from "../api/types";
import { ConsultIcon } from "./ConsultArt";

export interface NavItem {
  id: string;
  label: string;
}

interface Props {
  visualPreview?: boolean;
  sessions: SessionItem[];
  activeId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onDeleteSession: (id: string) => void;
  onLogout: () => void;
  username: string;
  isAdmin?: boolean;
  hideChats?: boolean;
  shellLabel?: string;
  navItems?: NavItem[];
  activeNav?: string;
  onNavSelect?: (id: string) => void;
  /** 是否展示问答会话区（从业者常开） */
  showSessions?: boolean;
  /** 问答导航项 id，用于高亮「问答」 */
  askNavId?: string;
}

export default function Sidebar({
  visualPreview,
  sessions,
  activeId,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onLogout,
  username,
  isAdmin = false,
  hideChats = false,
  shellLabel,
  navItems = [],
  activeNav,
  onNavSelect,
  showSessions = true,
  askNavId = "ask",
}: Props) {
  const chatsVisible = !hideChats && showSessions;
  const personal = askNavId === "chat";
  // 问答之外的工具入口（问答本身由上方会话区承担）
  const toolItems = navItems.filter((item) => item.id !== askNavId && item.id !== "chat");
  const askActive = activeNav === askNavId || activeNav === "chat";

  const navigation = toolItems.length > 0 && (
    <nav className="sidebar-nav" aria-label="工作台功能">
      {!visualPreview && <div className="sidebar-nav-label">{personal ? "案件与工具" : "工作台"}</div>}
      {(visualPreview ? navItems : toolItems).map((item) => (
        <Fragment key={item.id}>
          {visualPreview && (item.id === "scenes" || item.id === "publish") &&
            <div className="sidebar-nav-label">{item.id === "scenes" ? "法律工具" : "律师服务"}</div>}
          <button
            type="button"
            className={`sidebar-nav-item ${activeNav === item.id ? "active" : ""}`}
            aria-current={activeNav === item.id ? "page" : undefined}
            onClick={() => onNavSelect?.(item.id)}
          >
            {personal && <ConsultIcon name={item.id} />}
            {item.label}
          </button>
        </Fragment>
      ))}
    </nav>
  );

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <span className="logo">{personal ? <ConsultIcon name="scales" size={26} /> : "⚖️"}</span>
        <span className="sidebar-title">{shellLabel || "法律知识问答"}</span>
      </div>

      {visualPreview && <button className="ink-new" type="button" onClick={onNewSession}>
        <ConsultIcon name="plus" />新咨询
      </button>}
      {visualPreview && navigation}
      {chatsVisible && (
        <section className="sidebar-ask" aria-label="问答">
          {!visualPreview && <div className="sidebar-ask-head">
            <button
              type="button"
              className={`sidebar-ask-title ${askActive ? "active" : ""}`}
              onClick={() => onNavSelect?.(askNavId)}
            >
              {personal && <ConsultIcon name="chat" />}
              {navItems.find((item) => item.id === askNavId)?.label || "问答"}
            </button>
            <button type="button" className="btn-new-chat btn-new-chat-compact" onClick={onNewSession}>
              {personal && <ConsultIcon name="plus" size={16} />}
              {personal ? "新咨询" : "新对话"}
            </button>
          </div>}
          <ChatList
            visualPreview={visualPreview}
            sessions={sessions}
            personal={askNavId === "chat"}
            activeId={activeId}
            askActive={askActive}
            onSelect={onSelectSession}
            onDelete={onDeleteSession}
          />
        </section>
      )}

      {!visualPreview && navigation}

      {hideChats && navItems.length === 0 && (
        <div className="sidebar-body">
          <div className="sidebar-empty">管理后台 · 无问答入口</div>
        </div>
      )}

      <div className="sidebar-user">
        <span className="user-avatar">{personal ? username.slice(0, 1) : "👤"}</span>
        <span className="user-name">
          {username}
          {isAdmin && <span className="admin-badge">管理员</span>}
        </span>
        <button className="btn-ghost btn-sm" onClick={onLogout}>
          退出
        </button>
      </div>
    </aside>
  );
}

function ChatList({
  visualPreview,
  sessions,
  personal,
  activeId,
  askActive,
  onSelect,
  onDelete,
}: {
  visualPreview?: boolean;
  sessions: SessionItem[];
  personal: boolean;
  activeId: string | null;
  askActive: boolean;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const [manage, setManage] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const deletionNote = personal ? "已保存的案件不会一并删除。" : "";

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    setSelected((prev) =>
      prev.size === sessions.length ? new Set() : new Set(sessions.map((s) => s.id)),
    );
  };

  const deleteSelected = () => {
    if (selected.size === 0) return;
    if (!confirm(`确定删除选中的 ${selected.size} 个会话？此操作不可恢复。${deletionNote}`)) return;
    const ids = [...selected];
    api
      .batchDeleteSessions(ids)
      .then(() => {
        ids.forEach((id) => {
          if (id === activeId) onSelect("");
        });
        setSelected(new Set());
        setManage(false);
        window.dispatchEvent(new CustomEvent("sessions:changed"));
      })
      .catch(() => alert("删除失败"));
  };

  return (
    <div className="sidebar-ask-body">
      {(sessions.length > 0 || visualPreview) && (
        <div className="chat-toolbar chat-toolbar-mini">
          {visualPreview && <span>近期咨询</span>}
          {sessions.length > 0 && <button
            type="button"
            className={`btn-manage ${manage ? "active" : ""}`}
            onClick={() => {
              setManage((v) => !v);
              setSelected(new Set());
            }}
          >
            {manage ? "取消" : "管理"}
          </button>}
        </div>
      )}

      {manage && sessions.length > 0 && (
        <div className="manage-bar">
          <label className="manage-all">
            <input
              type="checkbox"
              checked={selected.size === sessions.length && sessions.length > 0}
              onChange={toggleAll}
            />
            全选
          </label>
          <span className="manage-count">已选 {selected.size}</span>
          <button className="manage-delete" disabled={selected.size === 0} onClick={deleteSelected}>
            删除
          </button>
        </div>
      )}

      <div className="chat-list">
        {sessions.length === 0 && (
          <div className="sidebar-empty">发送问题后，历史记录会显示在这里。</div>
        )}
        {sessions.map((s) => (
          <div
            key={s.id}
            className={`chat-item ${askActive && activeId === s.id ? "active" : ""} ${manage && selected.has(s.id) ? "selected" : ""}`}
            onClick={() => {
              if (manage) toggle(s.id);
              else onSelect(s.id);
            }}
          >
            {manage && (
              <input
                type="checkbox"
                className="chat-check"
                checked={selected.has(s.id)}
                onChange={() => toggle(s.id)}
                onClick={(e) => e.stopPropagation()}
              />
            )}
            <div className="chat-item-main">
              <div className="chat-item-title">{s.title}</div>
              <div className="chat-item-meta">
                {s.msg_count} 条 · {formatTime(s.updated_at)}
              </div>
            </div>
            {!manage && (
              <button
                className="chat-item-del"
                title="删除会话"
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm(`确定删除该会话？此操作不可恢复。${deletionNote}`)) onDelete(s.id);
                }}
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function formatTime(iso: string): string {
  try {
    const d = new Date(iso.replace(" ", "T"));
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    if (sameDay) {
      return d.toTimeString().slice(0, 5);
    }
    return `${d.getMonth() + 1}月${d.getDate()}日`;
  } catch {
    return iso.slice(5, 16);
  }
}

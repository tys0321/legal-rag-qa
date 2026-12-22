// 本人的律师咨询与草稿

import { useEffect, useRef, useState } from "react";
import { api, tokenStore } from "../api/client";
import type { LeadEvent, LeadItem } from "../api/types";
import LeadPublishForm from "./LeadPublishForm";

const states: Record<string, string> = {
  draft: "草稿", open: "待认领", claimed: "已认领", in_contact: "联系中",
  cancelled: "已撤回", closed: "已结束",
};
const events: Record<string, string> = {
  created: "创建咨询", published: "发布咨询", claimed: "律师认领",
  status: "状态变更", virtual_number: "模拟中间号", inbox: "站内信",
};
function draftHint(item: LeadItem) {
  const missing = [
    !item.scene && "类别",
    item.region.trim().length < 2 && "地区",
    item.summary.trim().length < 4 && "案情摘要",
  ].filter(Boolean);
  return missing.length ? "请补充" + missing.join("、") : "待填写联系方式并确认授权";
}

function eventText(event: LeadEvent) {
  if (event.event_type === "status") {
    return event.detail.split("->").map((code) => states[code.trim()] || "状态已更新").join(" → ");
  }
  if (event.event_type === "inbox" || event.event_type === "virtual_number") {
    try {
      const parsed = JSON.parse(event.detail);
      return String(parsed.message || parsed.virtual_number || "");
    } catch {
      return "已发起模拟联系";
    }
  }
  return "";
}

export default function MyLeadsPanel({ onDirty }: { onDirty: (value: boolean) => void }) {
  const [items, setItems] = useState<LeadItem[]>([]);
  const [active, setActive] = useState<LeadItem | null>(null);
  const [err, setErr] = useState("");
  const [draftsOnly, setDraftsOnly] = useState(false);
  const [notice, setNotice] = useState("");
  const drafts = items.filter(item => item.status === "draft");
  const visible = draftsOnly ? drafts : items;

  const [busy, setBusy] = useState(true);
  const detail = useRef<HTMLDivElement>(null);
  const currentUser = tokenStore.user()?.user_id;
  const canWithdraw = (item: LeadItem) =>
    item.user_id === currentUser && item.status === "open" && !item.claimed_by;

  const show = (item: LeadItem) => {
    setActive(item);
    if (item.status !== "draft") setDraftsOnly(false);
    setItems((prev) => prev.map((row) => row.id === item.id ? item : row));
  };

  const refresh = async (id?: number) => {
    setBusy(true);
    setErr("");
    setNotice("");
    try {
      const { items } = await api.listLeads({ scope: "mine" });
      setItems(items);
      if (id && items.some((row) => row.id === id)) show(await api.getLead(id));
      else setActive(null);
    } catch {
      setActive(null);
      setErr("咨询记录未能加载，请刷新重试。");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  useEffect(() => {
    if (active) detail.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [active?.id, active?.status]);

  const openDetail = async (id: number) => {
    setBusy(true);
    setErr("");
    setNotice("");
    try {
      show(await api.getLead(id));
    } catch (e) {
      setActive(null);
      setErr(e instanceof Error ? e.message : "加载详情失败");
    } finally {
      setBusy(false);
    }
  };

  const withdraw = async () => {
    if (busy || !active || !canWithdraw(active)) return;
    if (!window.confirm(`确认撤回「${active.title}」？撤回后律师将无法认领，咨询记录会保留。`)) return;
    setBusy(true);
    setErr("");
    setNotice("");
    try {
      const latest = await api.getLead(active.id);
      if (!canWithdraw(latest)) {
        show(latest);
        setErr("咨询状态已变化，已更新当前详情，未执行撤回。");
        return;
      }
      show(await api.updateLeadStatus(active.id, "cancelled"));
    } catch {
      await refresh(active.id);
      setErr("未能确认撤回结果，咨询状态可能已变化。请刷新并核对当前状态。");
    } finally {
      setBusy(false);
    }
  };

  if (active?.status === "draft") {
    return (
      <div ref={detail}>
        <LeadPublishForm
          key={active.id}
          savedDraft={active}
          onDirty={onDirty}
          onSaved={show}
          onBack={() => setActive(null)}
          onDeleted={() => {
            setItems(prev => prev.filter(item => item.id !== active.id));
            setActive(null);
            setNotice("草稿已删除。");
          }}
          onPublished={lead => {
            show(lead);
            setNotice(`咨询 #${lead.id} 已发布。`);
          }}
        />
      </div>
    );
  }

  return (
    <div className="lead-panel my-consultations">
      <div className="lead-toolbar">
        <h2>我的律师咨询</h2>
        <button type="button" className="btn-ghost" disabled={busy} onClick={() => void refresh(active?.id)}>
          刷新
        </button>
      </div>
      <div className="draft-filters" role="group" aria-label="筛选咨询">
        {[false, true].map(only => (
          <button key={String(only)} type="button" disabled={busy} aria-pressed={draftsOnly === only}
            onClick={() => {
              setDraftsOnly(only);
              setActive(null);
              setNotice("");
              setErr("");
            }}>
            {only ? `草稿（${drafts.length}）` : `全部（${items.length}）`}
          </button>
        ))}
      </div>
      {draftsOnly && drafts.length > 0 && (
        <p className="draft-explain">草稿不会进入律师广场，可随时编辑或删除。</p>
      )}
      {notice && <p role="status" className="case-notice">{notice}</p>}
      {err && !active && <p role="alert" className="form-msg error">{err}</p>}
      {visible.length === 0 ? (
        <p className="muted">{busy ? "正在读取…" : draftsOnly
          ? "暂无草稿。可在「找律师」填写标题后保存草稿。"
          : "暂无咨询记录。可在「找律师」创建咨询。"}</p>
      ) : (
        <ul className="lead-list">
          {visible.map((l) => (
            <li key={l.id}>
              <button type="button" disabled={busy} className="lead-card" onClick={() => void openDetail(l.id)}>
                <div className="lead-card-top">
                  <strong>{l.title}</strong>
                  <span className={`status-pill st-${l.status}`}>{states[l.status] || "待更新"}</span>
                </div>
                {l.status === "draft" ? (
                  <div className="lead-meta draft-meta">
                    <div>
                      {[l.scene, l.region, l.updated_at.slice(0, 16).replace("T", " ")].filter(Boolean).join(" · ")}
                      <p>{draftHint(l)}</p>
                    </div>
                    <span>继续编辑 →</span>
                  </div>
                ) : (
                  <div className="lead-meta">{l.scene} · {l.region} · {l.contact_masked}</div>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {active && (
        <div className="lead-detail" ref={detail}>
          <h3>
            #{active.id} {active.title}
          </h3>
          <p>{active.summary}</p>
          <p className="muted">
            状态 {states[active.status] || "待更新"}
            {active.virtual_number ? ` · 中间号 ${active.virtual_number}` : ""}
          </p>
          <ul className="event-list">
            {(active.events || []).map((e) => (
              <li key={e.id}>
                <span className="event-type">{events[e.event_type] || "咨询更新"}</span> {eventText(e)}
                <time>{e.created_at}</time>
              </li>
            ))}
          </ul>
          {err && <p role="alert" className="form-msg error">{err}</p>}
          <div className="btn-row">
            {canWithdraw(active) && (
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => void withdraw()}>撤回咨询</button>
            )}
            <button type="button" className="btn-ghost" disabled={busy} onClick={() => setActive(null)}>
              关闭详情
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

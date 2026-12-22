import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { FeedbackDetail, FeedbackItem } from "../../api/types";

interface Props {
  feedbacks: FeedbackItem[];
  fbStats: { total: number; useful: number; useless: number };
  setError: (message: string | null) => void;
}

export default function FeedbackPanel({ feedbacks, fbStats, setError }: Props) {
  const [fbFilter, setFbFilter] = useState<"all" | "useful" | "useless">("all");
  const [fbOpenId, setFbOpenId] = useState<number | null>(null);
  const [fbDetail, setFbDetail] = useState<FeedbackDetail | null>(null);
  const [fbDetailLoading, setFbDetailLoading] = useState(false);
  const filteredFeedbacks = useMemo(() => {
    if (fbFilter === "all") return feedbacks;
    return feedbacks.filter((f) => f.rating === fbFilter);
  }, [feedbacks, fbFilter]);

  useEffect(() => {
    if (fbOpenId == null) return;
    let cancelled = false;
    setFbDetailLoading(true);
    api.adminFeedbackDetail(fbOpenId)
      .then((detail) => { if (!cancelled) setFbDetail(detail); })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "加载反馈详情失败");
        setFbOpenId(null);
      })
      .finally(() => { if (!cancelled) setFbDetailLoading(false); });
    return () => { cancelled = true; };
  }, [fbOpenId, setError]);

  const toggleFeedbackDetail = (id: number) => {
    setFbDetail(null);
    setFbOpenId(current => current === id ? null : id);
  };
  const usefulRate =
    fbStats.total > 0 ? Math.round((fbStats.useful / fbStats.total) * 100) : null;

  return (
    <div className="admin-section ac-section-flush">
      <div className="fb-kpi-row">
        <div className="fb-kpi">
          <span>反馈总数</span>
          <strong>{fbStats.total}</strong>
        </div>
        <div className="fb-kpi ok">
          <span>有用</span>
          <strong>{fbStats.useful}</strong>
        </div>
        <div className="fb-kpi bad">
          <span>无用</span>
          <strong>{fbStats.useless}</strong>
        </div>
        <div className="fb-kpi rate">
          <span>有用率</span>
          <strong>{usefulRate == null ? "—" : `${usefulRate}%`}</strong>
          {fbStats.total > 0 && (
            <div className="ac-quality-bar" aria-hidden>
              <i style={{ width: `${usefulRate ?? 0}%` }} />
            </div>
          )}
        </div>
      </div>

      <div className="ac-fb-head">
        <p className="bk-hint" style={{ marginBottom: 0 }}>
          当前列表 {filteredFeedbacks.length} 条
        </p>
        <div className="ac-subtabs">
          {(
            [
              ["all", "全部"],
              ["useful", "有用"],
              ["useless", "无用"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={fbFilter === key ? "active" : ""}
              onClick={() => setFbFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <p className="bk-hint">
        有用/无用都要点开看完整问答，才能判断模型答得对不对、用户为何这样评。
      </p>

      {filteredFeedbacks.length === 0 ? (
        <div className="bk-empty">暂无反馈</div>
      ) : (
        <div className="lw-table-wrap">
          <table className="lw-table fb-table">
            <thead>
              <tr>
                <th className="fb-col-rating">评价</th>
                <th className="fb-col-user">用户</th>
                <th className="fb-col-q">用户提问</th>
                <th className="fb-col-preview">回答摘要</th>
                <th className="fb-col-comment">备注</th>
                <th className="fb-col-time">时间</th>
                <th className="fb-col-actions">操作</th>
              </tr>
            </thead>
            <tbody>
              {filteredFeedbacks.map((f) => {
                const useful = f.rating === "useful";
                const open = fbOpenId === f.id;
                const when = String(f.created_at || "")
                  .replace("T", " ")
                  .slice(0, 16);
                const qPreview = (f.question_preview || "").trim() || "—";
                const preview = (f.message_preview || "").trim() || "—";
                const comment = (f.comment || "").trim();
                return (
                  <Fragment key={f.id}>
                    <tr className={open ? "is-open" : undefined}>
                      <td className="fb-col-rating">
                        <span className={`fb-tag ${useful ? "ok" : "bad"}`}>
                          {useful ? "有用" : "无用"}
                        </span>
                      </td>
                      <td className="fb-col-user">
                        <div className="lw-user">
                          <strong title={f.username}>{f.username || "—"}</strong>
                          <span>#{f.user_id}</span>
                        </div>
                      </td>
                      <td className="fb-col-q" title={qPreview}>
                        {qPreview}
                      </td>
                      <td className="fb-col-preview" title={preview}>
                        {preview}
                      </td>
                      <td className="fb-col-comment" title={comment || undefined}>
                        {comment || <span className="fb-muted">—</span>}
                      </td>
                      <td className="fb-col-time">{when || "—"}</td>
                      <td className="fb-col-actions">
                        <button
                          type="button"
                          className="lw-link"
                          onClick={() => void toggleFeedbackDetail(f.id)}
                        >
                          {open ? "收起" : "看全文"}
                        </button>
                      </td>
                    </tr>
                    {open && (
                      <tr className="lw-detail-row">
                        <td colSpan={7}>
                          <div className="fb-detail">
                            {fbDetailLoading || !fbDetail ? (
                              <p className="fb-muted">加载问答上下文…</p>
                            ) : (
                              <>
                                <div className="fb-detail-meta">
                                  <span className={`fb-tag ${useful ? "ok" : "bad"}`}>
                                    {useful ? "有用" : "无用"}
                                  </span>
                                  <span>消息 #{fbDetail.message_id}</span>
                                  <span>会话 {fbDetail.session_id || "—"}</span>
                                </div>
                                <section className="fb-block">
                                  <h4>用户提问</h4>
                                  <pre>{fbDetail.question || "（未找到提问）"}</pre>
                                </section>
                                <section className="fb-block">
                                  <h4>助手回答</h4>
                                  <pre>{fbDetail.answer || "（无内容）"}</pre>
                                </section>
                                <section className="fb-block">
                                  <h4>用户备注</h4>
                                  <pre>
                                    {(fbDetail.comment || "").trim() || "（未填写）"}
                                  </pre>
                                </section>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

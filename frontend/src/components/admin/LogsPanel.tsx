import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { AdminLogItem } from "../../api/types";

export default function LogsPanel({ revision }: { revision: number }) {
  const [error, setError] = useState("");
  const [logs, setLogs] = useState<AdminLogItem[]>([]);

  const refresh = useCallback(async () => {
    try {
      const r = await api.adminLogs(100);
      setLogs(r.logs);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作日志加载失败");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh, revision]);

  const actionLabel: Record<string, string> = {
    delete_user: "删除用户",
    set_role: "修改角色",
    backup_create: "创建数据备份",
    backup_restore: "恢复数据备份",
    backup_delete: "删除数据备份",
    kb_upload: "上传文档",
    kb_delete: "删除文档",
    kb_ingest: "批量入库",
    lawyer_review: "律师审核",
    lawyer_revoke: "撤销律师认证",
  };

  return (
    <div className="admin-section ac-section-flush">
      {error && <p role="alert">{error}</p>}
      <div className="log-head">
        <h3>操作日志</h3>
        <button className="btn-ghost btn-sm" onClick={refresh}>
          刷新
        </button>
      </div>
      <div className="log-list">
        {logs.length === 0 && <div className="bk-empty">暂无操作记录</div>}
        {logs.map((l) => (
          <div className="log-item" key={l.id}>
            <span className="log-action">{actionLabel[l.action] || l.action}</span>
            <span className="log-detail">{l.detail}</span>
            <span className="log-meta">
              {l.actor_name} · {l.created_at}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

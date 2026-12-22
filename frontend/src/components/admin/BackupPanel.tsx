import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { SnapshotItem } from "../../api/types";
import { paginate } from "./paginate";

export default function BackupPanel({ revision }: { revision: number }) {
  const [snapshots, setSnapshots] = useState<SnapshotItem[]>([]);
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [msgType, setMsgType] = useState<"ok" | "err">("ok");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const refresh = useCallback(async () => {
    try {
      const r = await api.backupList();
      setSnapshots(r.snapshots);
    } catch (err) {
      setMsgType("err");
      setMsg(err instanceof Error ? err.message : "加载失败");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh, revision]);

  const create = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const s = await api.backupCreate(desc.trim());
      setMsgType("ok");
      setMsg(`已创建备份「${s.description || s.name}」（${s.size_mb} MB）`);
      setDesc("");
      setPage(1);
      await refresh();
    } catch (err) {
      setMsgType("err");
      setMsg(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  const restore = async (s: SnapshotItem) => {
    if (
      !confirm(
        `确定恢复到「${s.description || s.name}」？\n当前数据会被覆盖，建议先再创建一份备份作为保险。`,
      )
    )
      return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.backupRestore(s.name);
      setMsgType("ok");
      setMsg(`已恢复该备份（还原 ${r.count} 个文件）`);
      await refresh();
    } catch (err) {
      setMsgType("err");
      setMsg(err instanceof Error ? err.message : "恢复失败");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (s: SnapshotItem) => {
    if (!confirm(`确定删除备份「${s.description || s.name}」？此操作不可撤销。`)) return;
    try {
      await api.backupDelete(s.name);
      setMsgType("ok");
      setMsg(`已删除备份「${s.description || s.name}」`);
      await refresh();
    } catch (err) {
      setMsgType("err");
      setMsg(err instanceof Error ? err.message : "删除失败");
    }
  };

  const fmtTime = (t: string) => {
    if (!t) return "";
    try {
      const d = new Date(
        t.replace(/(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/, "$1-$2-$3T$4:$5:$6"),
      );
      return isNaN(d.getTime()) ? t : d.toLocaleString("zh-CN");
    } catch {
      return t;
    }
  };

  const sq = search.trim().toLowerCase();
  const filtered = snapshots.filter((s) => {
    if (!sq) return true;
    return (
      (s.description || "").toLowerCase().includes(sq) ||
      (s.name || "").toLowerCase().includes(sq) ||
      fmtTime(s.created_at).toLowerCase().includes(sq)
    );
  });
  const { pageCount, safePage, slice: paged } = paginate(filtered, page, pageSize);
  const totalMb = snapshots.reduce((sum, s) => sum + (Number(s.size_mb) || 0), 0);

  return (
    <div className="admin-section bk-panel ac-section-flush">
      <div className="bk-head">
        <div>
          <h3>数据备份</h3>
          <p className="bk-sub">备份用户、会话与知识库等运行数据。代码发版请用 Git。</p>
        </div>
        <button type="button" className="btn-ghost btn-sm" onClick={() => void refresh()} disabled={busy}>
          刷新
        </button>
      </div>

      <div className="bk-coverage">
        <span className="bk-chip">用户账号</span>
        <span className="bk-chip">会话消息</span>
        <span className="bk-chip">知识库索引</span>
        <span className="bk-chip muted">代码 → Git</span>
      </div>

      <div className="bk-create-card">
        <div className="bk-create-label">
          <strong>新建数据备份</strong>
          <span>上线、大批量入库或清库前建议先备份</span>
        </div>
        <div className="bk-create">
          <input
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !busy) void create();
            }}
            placeholder="说明（可选）：如上线前、测评数据备份…"
            className="bk-input"
            disabled={busy}
          />
          <button
            type="button"
            className="btn-primary btn-sm bk-create-btn"
            onClick={() => void create()}
            disabled={busy}
          >
            {busy ? "处理中…" : "创建备份"}
          </button>
        </div>
      </div>

      {msg && <div className={`bk-msg ${msgType === "err" ? "err" : ""}`}>{msg}</div>}

      <div className="bk-list-head">
        <div className="bk-list-title">
          已有备份
          <span className="bk-count">
            {filtered.length}/{snapshots.length}
            {snapshots.length > 0 ? ` · 共 ${totalMb.toFixed(1)} MB` : ""}
          </span>
        </div>
        {snapshots.length > 0 && (
          <div className="au-toolbar bk-toolbar">
            <input
              className="au-search"
              placeholder="搜索说明 / 文件名 / 时间…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <div className="au-filters">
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
        )}
      </div>

      <div className="bk-list">
        {snapshots.length === 0 ? (
          <div className="bk-empty-state">
            <div className="bk-empty-icon" aria-hidden>
              ◎
            </div>
            <div className="bk-empty-title">还没有数据备份</div>
            <div className="bk-empty-desc">
              这里只备份运行数据。功能代码请用 Git 提交；恢复备份会覆盖当前业务数据。
            </div>
          </div>
        ) : filtered.length === 0 ? (
          <div className="bk-empty">无匹配备份</div>
        ) : (
          paged.map((s, idx) => (
            <div className="bk-item" key={s.name}>
              <div className="bk-index" aria-hidden>
                {String((safePage - 1) * pageSize + idx + 1).padStart(2, "0")}
              </div>
              <div className="bk-info">
                <div className="bk-name-row">
                  <div className="bk-name">{s.description || s.name}</div>
                  {!s.description && <span className="bk-tag">未命名</span>}
                  {idx === 0 && safePage === 1 && <span className="bk-tag latest">最近</span>}
                </div>
                <div className="bk-meta">
                  <span>{fmtTime(s.created_at) || "时间未知"}</span>
                  <span className="bk-dot">·</span>
                  <span className="bk-size">{s.size_mb} MB</span>
                  <span className="bk-dot">·</span>
                  <span className="bk-id" title={s.name}>
                    {s.name}
                  </span>
                </div>
              </div>
              <div className="bk-actions">
                <button
                  type="button"
                  className="btn-sm bk-restore"
                  disabled={busy}
                  onClick={() => void restore(s)}
                >
                  恢复
                </button>
                <button
                  type="button"
                  className="btn-sm btn-danger"
                  disabled={busy}
                  onClick={() => void remove(s)}
                >
                  删除
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {filtered.length > 0 && (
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
            第 {safePage} / {pageCount} 页 · 共 {filtered.length} 个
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

      <p className="bk-foot">恢复会覆盖当前业务数据；删除备份后无法找回。代码回退请用 Git。</p>
    </div>
  );
}

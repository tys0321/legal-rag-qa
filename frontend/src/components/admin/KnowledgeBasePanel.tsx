import { useRef, useState, type ChangeEvent } from "react";
import { useDocuments } from "../../hooks/useDocuments";

export default function KnowledgeBasePanel({ revision }: { revision: number }) {
  const { documents, loading, uploading, error, refresh, upload, remove } = useDocuments(revision);
  const [toast, setToast] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const res = await upload(file);
    setToast(res.message);
    setTimeout(() => setToast(null), 4000);
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <div className="admin-section ac-section-flush">
      <div className="log-head">
        <h3>知识库文档（{documents.length}）</h3>
        <button className="btn-ghost btn-sm" onClick={() => void refresh()} disabled={loading}>
          {loading ? "刷新中…" : "刷新"}
        </button>
      </div>
      <p className="bk-hint">支持 docx / pdf / txt / md；扫描件自动 OCR。入库后可用于问答与法规检索。</p>
      <input
        ref={fileRef}
        type="file"
        accept=".docx,.pdf,.txt,.md"
        hidden
        onChange={(e) => void onFile(e)}
      />
      <div className="bk-create">
        <button
          className="btn-primary btn-sm"
          disabled={uploading}
          onClick={() => fileRef.current?.click()}
        >
          {uploading ? "上传解析中…" : "上传文档"}
        </button>
      </div>
      {toast && <div className="bk-msg">{toast}</div>}
      {error && <div className="err-text">{error}</div>}
      <div className="admin-users" style={{ marginTop: 12 }}>
        {documents.length === 0 && !loading && <div className="bk-empty">暂无文档</div>}
        {documents.slice(0, 300).map((d) => (
          <div className="admin-user" key={d.doc_id}>
            <div className="au-info">
              <span className="au-name">{d.title}</span>
              <span className="au-meta">
                {d.category || "未分类"} · {d.chunks} 块
                {d.effective_status ? ` · ${d.effective_status}` : ""}
              </span>
            </div>
            <div className="au-actions">
              <button
                className="btn-sm btn-danger"
                onClick={() => {
                  if (confirm(`确定从知识库删除「${d.title}」？`)) void remove(d.doc_id);
                }}
              >
                删除
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

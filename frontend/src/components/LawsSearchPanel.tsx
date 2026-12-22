// 法规检索页：调用混合检索（BM25 + 向量 + 重排）

import { useState } from "react";
import { api } from "../api/client";
import type { LawHit } from "../api/types";
import LegalSearchBox from "./LegalSearchBox";
import SourceCard from "./SourceCard";

export default function LawsSearchPanel() {
  const [items, setItems] = useState<LawHit[]>([]);
  const [searched, setSearched] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const search = async (query: string) => {
    setSearched("");
    setItems([]);
    setBusy(true);
    setErr("");
    try {
      const res = await api.searchLaws(query, 10);
      setItems(res.items);
      setSearched(query);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "检索失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lead-panel laws-panel">
      <h2>法规检索</h2>
      <p className="muted">按名称、条号或问题查找法规，查看条文和效力状态。</p>
      <LegalSearchBox kind="laws" busy={busy} onSearch={search} />
      {searched && <p className="muted" role="status">
        {items.length ? `“${searched}” 找到 ${items.length} 条相关法规条文` : `没有找到与“${searched}”相关的结果，试试减少关键词。`}
      </p>}
      {err && <p className="form-msg error">{err}</p>}
      <SourceCard
        sources={items.map((hit) => ({
          id: hit.id,
          title: hit.title,
          article: hit.article,
          text: hit.text,
          category: hit.category,
          score: hit.score,
          match: hit.match,
          effective_status: hit.effective_status,
          effective_detail: hit.effective_detail,
          effective_id: hit.effective_id,
          page: hit.page,
        }))}
        title="检索结果"
      />
    </div>
  );
}

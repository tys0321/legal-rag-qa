// 类案卡：司法解释 / 批复 / 指导性文件（向量检索）

import { useState } from "react";
import { api } from "../api/client";
import type { CaseHit } from "../api/types";
import LegalSearchBox from "./LegalSearchBox";
import SourceCard from "./SourceCard";

const KIND_LABEL: Record<string, string> = {
  judicial_interp: "司法解释",
  guiding_case: "指导案例/公报",
  reply: "批复/答复",
  decision: "决定",
  reference: "参考材料",
};

export default function CasesSearchPanel() {
  const [items, setItems] = useState<CaseHit[]>([]);
  const [notice, setNotice] = useState("");
  const [searched, setSearched] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const search = async (query: string) => {
    setSearched("");
    setItems([]);
    setNotice("");
    setBusy(true);
    setErr("");
    try {
      const res = await api.searchCases(query, 8);
      setItems(res.items);
      setNotice(res.notice || "");
      setSearched(query);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "检索失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lead-panel cases-panel">
      <h2>类案参考</h2>
      <p className="muted">按争议焦点查找相关司法解释、批复和指导案例。</p>
      <LegalSearchBox kind="cases" busy={busy} onSearch={search} />
      {notice && <div className="risk-banner warn inline">{notice}</div>}
      {searched && <p className="muted" role="status">
        {items.length ? `“${searched}” 找到 ${items.length} 条相关材料` : `没有找到与“${searched}”相关的结果，试试减少关键词。`}
      </p>}
      {err && <p className="form-msg error">{err}</p>}

      <SourceCard
        sources={items.map((hit) => ({
          id: hit.id,
          title: hit.title,
          text: hit.text,
          category: `${KIND_LABEL[hit.kind] || hit.kind}${hit.category ? ` · ${hit.category}` : ""}`,
          score: hit.score,
        }))}
        title="参考材料"
      />
    </div>
  );
}

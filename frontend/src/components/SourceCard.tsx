// 统一引用卡片：效力徽章 + 正文可展开

import { useState } from "react";

export type SourceLike = {
  id?: string;
  title?: string;
  article?: string;
  text?: string;
  category?: string;
  page?: number;
  score?: number;
  match?: string | null;
  effective_status?: string;
  effective_detail?: string;
  effective_id?: string;
};

function statusClass(status: string) {
  if (status === "现行有效") return "st-ok";
  if (/废止|失效|未生效|未施行|停止/.test(status)) return "st-repealed";
  if (status === "已修订") return "st-revised";
  return "st-partial";
}

// 旧会话、旧报告曾把未检测到失效标记的来源默认写为现行有效。
export function sourceStatus(source: SourceLike) {
  const detail = source.effective_detail?.trim();
  const status = source.effective_status?.trim();
  if (!status || (status === "现行有效" && (!detail || /未检测到|未发现|未见|未核|待核|推断/.test(detail)))) {
    return "效力待核实";
  }
  return status;
}

export function SourceStatus({ source }: { source: SourceLike }) {
  const status = sourceStatus(source);
  return <span className={`src-tag ${statusClass(status)}`}>{status}</span>;
}

export function SourceDetail({ source }: { source: SourceLike }) {
  const status = sourceStatus(source);
  const legacy = status !== source.effective_status;
  const detail = legacy ? "此记录缺少效力核验信息，请核对原文及适用版本。" : source.effective_detail;
  const id = source.effective_id;
  const url = status === "现行有效" && source.title && id && /^[a-f0-9]{32}$/.test(id)
    ? `https://flk.npc.gov.cn/detail?id=${id}&fileId=&type=&title=${encodeURIComponent(source.title)}`
    : null;
  return detail ? <p className={status === "现行有效" ? "src-eff verified" : "src-eff"}>
    {detail}
    {url && <> <a href={url} target="_blank" rel="noopener noreferrer">查看官方原文 ↗</a></>}
  </p> : null;
}

interface Props {
  sources: SourceLike[];
  title?: string;
}

export default function SourceCard({ sources, title = "引用" }: Props) {
  const [openId, setOpenId] = useState<string | null>(sources[0]?.id ?? null);
  if (!sources.length) return null;

  return (
    <section className="opinion-section source-card-list">
      <h3>{title}</h3>
      <ul className="source-cards">
        {sources.map((s, i) => {
          const key = s.id || String(i);
          const open = openId === key;
          const showStatus = !!s.effective_status || !!s.effective_detail;
          const warn = showStatus && sourceStatus(s) !== "现行有效";
          return (
            <li key={key} className={`source-card ${warn ? "source-card-warn" : ""}`}>
              <button
                type="button"
                className="source-card-head"
                onClick={() => setOpenId(open ? null : key)}
              >
                <span className="src-num">{i + 1}</span>
                <span className="source-card-title">
                  {s.title || "未命名"}
                  {s.article ? ` · ${s.article}` : ""}
                </span>
                {showStatus && <SourceStatus source={s} />}
                {s.match === "article" && <span className="src-tag">条款匹配</span>}
              </button>
              {open && (
                <div className="source-card-body">
                  {showStatus && <SourceDetail source={s} />}
                  <p className="law-excerpt">{s.text || "（无摘录正文）"}</p>
                  <p className="muted">
                    {s.category || ""}
                    {typeof s.score === "number" ? ` · 相关度 ${s.score.toFixed?.(3) ?? s.score}` : ""}
                    {s.page ? ` · 第${s.page}页` : ""}
                  </p>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

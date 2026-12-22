import { Fragment, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { LawyerProfile } from "../../api/types";
import { paginate } from "./paginate";

const PROF_LABEL: Record<string, string> = {
  lawyer: "律师",
  judge: "法官",
  prosecutor: "检察官",
};

function matchLawyer(p: LawyerProfile, q: string): boolean {
  if (!q) return true;
  const hay = [
    p.username || "",
    String(p.user_id),
    p.profession || "",
    PROF_LABEL[p.profession || ""] || "",
    p.license_no || "",
    p.region || "",
    ...(p.specialties || []),
  ]
    .join(" ")
    .toLowerCase();
  return hay.includes(q);
}

interface Props {
  lawyerSub: "pending" | "approved";
  pendingLawyers: LawyerProfile[];
  approvedLawyers: LawyerProfile[];
  refresh: () => Promise<void>;
  setError: (message: string | null) => void;
}

export default function LawyersPanel({ lawyerSub, pendingLawyers, approvedLawyers, refresh, setError }: Props) {
  const [lawyerDetailId, setLawyerDetailId] = useState<number | null>(null);
  const [selectedPending, setSelectedPending] = useState<number[]>([]);
  const [batchBusy, setBatchBusy] = useState(false);
  const [pendingSearch, setPendingSearch] = useState("");
  const [pendingPage, setPendingPage] = useState(1);
  const [pendingPageSize, setPendingPageSize] = useState(10);
  const [approvedSearch, setApprovedSearch] = useState("");
  const [approvedPage, setApprovedPage] = useState(1);
  const [approvedPageSize, setApprovedPageSize] = useState(10);

  useEffect(() => {
    setSelectedPending([]);
  }, [pendingLawyers]);

  const batchReview = async (approve: boolean) => {
    if (selectedPending.length === 0) return;
    const action = approve ? "通过" : "驳回";
    if (!confirm(`确定批量${action}选中的 ${selectedPending.length} 份申请？`)) return;
    setBatchBusy(true);
    setError(null);
    try {
      const r = await api.adminLawyerBatchReview(
        selectedPending,
        approve,
        approve ? "" : "材料不完整",
      );
      window.dispatchEvent(
        new CustomEvent("app:toast", {
          detail: {
            message: `批量${action}完成：成功 ${r.ok}，失败 ${r.fail}`,
            type: r.fail ? "warn" : "success",
          },
        }),
      );
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "批量审核失败");
    } finally {
      setBatchBusy(false);
    }
  };

  const openLawyerFile = async (userId: number, filename: string) => {
    try {
      const blob = await api.adminLawyerFile(userId, filename);
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener,noreferrer");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开材料失败");
    }
  };

  const revokeLawyer = async (p: LawyerProfile) => {
    const name = p.username || `用户#${p.user_id}`;
    if (!confirm(`确定撤销「${name}」的律师认证？撤销后其律师写操作将不可用。`)) return;
    try {
      await api.adminLawyerRevoke(p.user_id, "管理员撤销认证");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "撤销失败");
    }
  };

  const renderLawyerMaterials = (p: LawyerProfile) => {
    const files = p.license_files || [];
    if (files.length === 0) {
      return <div className="au-meta">未上传执业证材料（演示申请或仅填了文本信息）</div>;
    }
    return (
      <div className="lawyer-files">
        {files.map((f) => (
          <button
            key={f}
            type="button"
            className="btn-sm lawyer-file-btn"
            onClick={() => void openLawyerFile(p.user_id, f)}
          >
            查看 {f.split(".").pop()?.toUpperCase() || "文件"}
          </button>
        ))}
      </div>
    );
  };

  const pendingQ = pendingSearch.trim().toLowerCase();
  const filteredPending = pendingLawyers.filter((p) => matchLawyer(p, pendingQ));
  const {
    pageCount: pendingPageCount,
    safePage: pendingSafePage,
    slice: pagedPending,
  } = paginate(filteredPending, pendingPage, pendingPageSize);

  const approvedQ = approvedSearch.trim().toLowerCase();
  const filteredApproved = approvedLawyers.filter((p) => matchLawyer(p, approvedQ));
  const {
    pageCount: approvedPageCount,
    safePage: approvedSafePage,
    slice: pagedApproved,
  } = paginate(filteredApproved, approvedPage, approvedPageSize);

  const renderListToolbar = (
    value: string,
    onSearch: (v: string) => void,
    size: number,
    onSize: (n: number) => void,
    placeholder: string,
  ) => (
    <div className="au-toolbar">
      <input
        className="au-search"
        placeholder={placeholder}
        value={value}
        onChange={(e) => onSearch(e.target.value)}
      />
      <div className="au-filters">
        <select
          className="au-page-size"
          value={size}
          onChange={(e) => onSize(Number(e.target.value))}
          aria-label="每页条数"
        >
          <option value={10}>每页 10</option>
          <option value={20}>每页 20</option>
          <option value={50}>每页 50</option>
        </select>
      </div>
    </div>
  );

  const renderListPager = (
    filteredLen: number,
    safe: number,
    count: number,
    setPg: (fn: (p: number) => number) => void,
  ) =>
    filteredLen > 0 ? (
      <div className="au-pager">
        <button
          type="button"
          className="btn-sm"
          disabled={safe <= 1}
          onClick={() => setPg((p) => Math.max(1, p - 1))}
        >
          上一页
        </button>
        <span className="au-pager-info">
          第 {safe} / {count} 页 · 共 {filteredLen} 人
        </span>
        <button
          type="button"
          className="btn-sm"
          disabled={safe >= count}
          onClick={() => setPg((p) => Math.min(count, p + 1))}
        >
          下一页
        </button>
      </div>
    ) : null;

  return (
    <div className="admin-section ac-section-flush">
      {lawyerSub === "pending" ? (
        <>
          <p className="bk-hint">
            核对证号与附件后审核；通过后该账号固定进入对应职业工作台（律师/法官/检察官）。
          </p>
          {renderListToolbar(
            pendingSearch,
            (v) => {
              setPendingSearch(v);
              setPendingPage(1);
            },
            pendingPageSize,
            (n) => {
              setPendingPageSize(n);
              setPendingPage(1);
            },
            "搜索用户名 / ID / 证号 / 地区 / 擅长…",
          )}
          {pendingLawyers.length === 0 ? (
            <div className="bk-empty">暂无待审申请</div>
          ) : filteredPending.length === 0 ? (
            <div className="bk-empty">无匹配结果</div>
          ) : (
            <>
              <div className="lw-table-wrap">
                <table className="lw-table">
                  <thead>
                    <tr>
                      <th className="lw-col-check">
                        <input
                          type="checkbox"
                          aria-label="全选"
                          checked={filteredPending.every((p) =>
                            selectedPending.includes(p.user_id),
                          )}
                          onChange={(e) => {
                            if (e.target.checked) {
                              setSelectedPending(filteredPending.map((p) => p.user_id));
                            } else {
                              setSelectedPending([]);
                            }
                          }}
                        />
                      </th>
                      <th className="lw-col-user">申请人</th>
                      <th className="lw-col-prof">职业</th>
                      <th className="lw-col-license">证号</th>
                      <th className="lw-col-region">地区</th>
                      <th className="lw-col-spec">擅长</th>
                      <th className="lw-col-files">材料</th>
                      <th className="lw-col-actions">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pagedPending.map((p) => {
                      const open = lawyerDetailId === p.user_id;
                      const fileCount = (p.license_files || []).length;
                      const checked = selectedPending.includes(p.user_id);
                      const specs = (p.specialties || []).join("、") || "—";
                      return (
                        <Fragment key={p.user_id}>
                          <tr className={open ? "is-open" : undefined}>
                            <td className="lw-col-check">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) => {
                                  setSelectedPending((prev) =>
                                    e.target.checked
                                      ? [...prev, p.user_id]
                                      : prev.filter((id) => id !== p.user_id),
                                  );
                                }}
                              />
                            </td>
                            <td className="lw-col-user">
                              <div className="lw-user">
                                <strong>{p.username || `用户#${p.user_id}`}</strong>
                                <span>#{p.user_id}</span>
                              </div>
                            </td>
                            <td className="lw-col-prof">
                              <span className="lw-prof-badge">
                                {PROF_LABEL[p.profession || "lawyer"] || "律师"}
                              </span>
                            </td>
                            <td className="lw-col-license">
                              <code>{p.license_no || "—"}</code>
                            </td>
                            <td className="lw-col-region">{p.region || "—"}</td>
                            <td className="lw-col-spec" title={specs}>
                              {specs}
                            </td>
                            <td className="lw-col-files">
                              <span className={fileCount ? "lw-file-ok" : "lw-file-none"}>
                                {fileCount ? `${fileCount} 份` : "无"}
                              </span>
                            </td>
                            <td className="lw-col-actions">
                              <div className="lw-ops">
                                <button
                                  type="button"
                                  className="lw-link"
                                  onClick={() =>
                                    setLawyerDetailId(open ? null : p.user_id)
                                  }
                                >
                                  {open ? "收起" : "资料"}
                                </button>
                                <button
                                  type="button"
                                  className="lw-link ok"
                                  onClick={() =>
                                    void api
                                      .adminLawyerReview(p.user_id, true)
                                      .then(refresh)
                                      .catch((e) =>
                                        setError(
                                          e instanceof Error ? e.message : "审核失败",
                                        ),
                                      )
                                  }
                                >
                                  通过
                                </button>
                                <button
                                  type="button"
                                  className="lw-link danger"
                                  onClick={() =>
                                    void api
                                      .adminLawyerReview(
                                        p.user_id,
                                        false,
                                        "材料不完整",
                                      )
                                      .then(refresh)
                                      .catch((e) =>
                                        setError(
                                          e instanceof Error ? e.message : "审核失败",
                                        ),
                                      )
                                  }
                                >
                                  驳回
                                </button>
                              </div>
                            </td>
                          </tr>
                          {open && (
                            <tr className="lw-detail-row">
                              <td colSpan={8}>
                                <div className="lawyer-detail">
                                  {renderLawyerMaterials(p)}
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
              {selectedPending.length > 0 && (
                <div className="ac-batch-bar sticky">
                  <span className="ac-batch-count">
                    已选 {selectedPending.length} 项
                  </span>
                  <button
                    type="button"
                    className="ac-btn-pass"
                    disabled={batchBusy}
                    onClick={() => void batchReview(true)}
                  >
                    批量通过
                  </button>
                  <button
                    type="button"
                    className="ac-btn-reject"
                    disabled={batchBusy}
                    onClick={() => void batchReview(false)}
                  >
                    批量驳回
                  </button>
                  <button
                    type="button"
                    className="lw-link"
                    onClick={() => setSelectedPending([])}
                  >
                    取消选择
                  </button>
                </div>
              )}
              {renderListPager(
                filteredPending.length,
                pendingSafePage,
                pendingPageCount,
                setPendingPage,
              )}
            </>
          )}
        </>
      ) : (
        <>
          <p className="bk-hint">撤销后对方需重新提交认证材料。</p>
          {renderListToolbar(
            approvedSearch,
            (v) => {
              setApprovedSearch(v);
              setApprovedPage(1);
            },
            approvedPageSize,
            (n) => {
              setApprovedPageSize(n);
              setApprovedPage(1);
            },
            "搜索用户名 / ID / 职业 / 证号 / 地区…",
          )}
          {approvedLawyers.length === 0 ? (
            <div className="bk-empty">暂无已通过认证</div>
          ) : filteredApproved.length === 0 ? (
            <div className="bk-empty">无匹配结果</div>
          ) : (
            <>
              <div className="lw-table-wrap">
                <table className="lw-table">
                  <thead>
                    <tr>
                      <th className="lw-col-user">从业者</th>
                      <th className="lw-col-prof">职业</th>
                      <th className="lw-col-license">证号</th>
                      <th className="lw-col-region">地区</th>
                      <th className="lw-col-spec">方向</th>
                      <th className="lw-col-time">审核时间</th>
                      <th className="lw-col-actions">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pagedApproved.map((p) => {
                      const open = lawyerDetailId === p.user_id;
                      const specs = (p.specialties || []).join("、") || "—";
                      return (
                        <Fragment key={`ok-${p.user_id}`}>
                          <tr className={open ? "is-open" : undefined}>
                            <td className="lw-col-user">
                              <div className="lw-user">
                                <strong>{p.username || `用户#${p.user_id}`}</strong>
                                <span>#{p.user_id}</span>
                              </div>
                            </td>
                            <td className="lw-col-prof">
                              <span className="lw-prof-badge">
                                {PROF_LABEL[p.profession || "lawyer"] || "律师"}
                              </span>
                            </td>
                            <td className="lw-col-license">
                              <code>{p.license_no || "—"}</code>
                            </td>
                            <td className="lw-col-region">{p.region || "—"}</td>
                            <td className="lw-col-spec" title={specs}>
                              {specs}
                            </td>
                            <td className="lw-col-time">
                              {p.reviewed_at
                                ? String(p.reviewed_at).replace("T", " ").slice(0, 16)
                                : "—"}
                            </td>
                            <td className="lw-col-actions">
                              <div className="lw-ops">
                                <button
                                  type="button"
                                  className="lw-link"
                                  onClick={() =>
                                    setLawyerDetailId(open ? null : p.user_id)
                                  }
                                >
                                  {open ? "收起" : "资料"}
                                </button>
                                <button
                                  type="button"
                                  className="lw-link danger"
                                  onClick={() => void revokeLawyer(p)}
                                >
                                  撤销
                                </button>
                              </div>
                            </td>
                          </tr>
                          {open && (
                            <tr className="lw-detail-row">
                              <td colSpan={7}>
                                <div className="lawyer-detail">
                                  {renderLawyerMaterials(p)}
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
              {renderListPager(
                filteredApproved.length,
                approvedSafePage,
                approvedPageCount,
                setApprovedPage,
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}

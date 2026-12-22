// 用户发布案源需求

import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { LeadItem } from "../api/types";
import { contactError, isCnMobile } from "../utils/validation";
import "../styles/leadDrafts.css";

const SCENES = [
  "劳动用工",
  "房屋租赁",
  "婚姻家事",
  "交通事故",
  "消费维权",
  "行政诉讼",
  "合同纠纷",
];

interface Props {
  defaultScene?: string;
  prefill?: { title: string; summary: string };
  savedDraft?: LeadItem;
  onDirty: (value: boolean) => void;
  onSaved?: (lead: LeadItem) => void;
  onDeleted?: () => void;
  onBack?: () => void;
  onPublished?: (lead: LeadItem) => void;
}

export default function LeadPublishForm({
  defaultScene = "", prefill, savedDraft, onDirty, onSaved, onDeleted, onBack, onPublished,
}: Props) {
  const [draftId, setDraftId] = useState(savedDraft?.id);
  const [title, setTitle] = useState(savedDraft?.title ?? prefill?.title ?? "");
  const [summary, setSummary] = useState(savedDraft?.summary ?? prefill?.summary ?? "");
  const [scene, setScene] = useState(savedDraft?.scene ?? defaultScene);
  const [region, setRegion] = useState(savedDraft?.region ?? "");
  const [contact, setContact] = useState("");
  const [firmVisible, setFirmVisible] = useState(false);
  const [allowPush, setAllowPush] = useState(false);
  const [publishConsent, setPublishConsent] = useState(false);
  const [scenes, setScenes] = useState(SCENES);
  const [action, setAction] = useState<"save" | "delete" | "publish" | null>(null);
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<{ action: typeof action; message: string } | null>(null);
  const mounted = useRef(false);
  const busy = action !== null;

  useEffect(() => {
    mounted.current = true;
    api.listScenes().then(({ mvp_ids }) => {
      if (mvp_ids.length) {
        setScenes(mvp_ids);
        setScene((value) => mvp_ids.includes(value) ? value : "");
      }
    }).catch(() => undefined);
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    onDirty(dirty);
    if (!dirty) return;
    return () => onDirty(false);
  }, [dirty, onDirty]);

  useEffect(() => {
    setPublishConsent(false);
  }, [title, summary, scene, region, contact, allowPush, firmVisible]);

  const fields = {
    title: title.trim(), summary: summary.trim(), region: region.trim(),
    scene: scenes.includes(scene) ? scene : "",
  };
  const canSave = fields.title.length >= 2 && title.length <= 120 && summary.length <= 4000;
  const contactIssue = contact.includes("*") ? "请重新填写联系方式，不能含星号。" : contactError(contact);
  const ready = canSave && publishConsent && fields.scene && fields.summary.length >= 4 &&
    fields.region.length >= 2 && !contactIssue;

  const submit = async (mode: "save" | "delete" | "publish") => {
    if (busy || (mode === "save" && !canSave) || (mode === "publish" && !ready)) return;
    if (mode === "delete" && (!savedDraft || !window.confirm(
      `确定删除草稿「${savedDraft.title}」吗？草稿和未保存的修改将无法恢复，原案件不受影响。`
    ))) return;
    setAction(mode);
    setError(null);
    setNotice("");
    try {
      if (mode === "delete") {
        if (!savedDraft) return;
        await api.deleteLeadDraft(savedDraft.id);
        if (mounted.current) onDeleted?.();
        return;
      }
      if (mode === "save") {
        const lead = draftId ? await api.updateLeadDraft(draftId, fields) : await api.createLeadDraft(fields);
        if (!mounted.current) return;
        setDraftId(lead.id);
        setTitle(lead.title);
        setSummary(lead.summary);
        setRegion(lead.region);
        setScene(lead.scene);
        setNotice(`草稿 #${lead.id} 已保存，尚未发布。可在「我的律师咨询」的「草稿」中继续编辑。`);
        onSaved?.(lead);
      } else {
        const body = {
          ...fields, contact: contact.trim(), firm_visible: firmVisible,
          allow_push: allowPush, publish: true,
        };
        const lead = draftId ? await api.publishLeadDraft(draftId, body) : await api.createLead(body);
        if (!mounted.current) return;
        setDraftId(undefined);
        setTitle("");
        setSummary("");
        setNotice(`已发布咨询 #${lead.id}，联系方式已脱敏为 ${lead.contact_masked}`);
        onPublished?.(lead);
      }
      setDirty(false);
      setContact("");
      setFirmVisible(false);
      setAllowPush(false);
      setPublishConsent(false);
    } catch (e) {
      setError({ action: mode, message: e instanceof Error ? e.message : "操作未成功，请稍后重试。" });
    } finally {
      setAction(null);
    }
  };

  return (
    <div className="lead-panel lead-editor">
      {onBack && <div className="draft-toolbar">
        <button type="button" disabled={busy} className="btn-ghost" onClick={() => {
          if (!dirty || window.confirm("有未保存的更改，确定放弃并返回咨询列表吗？")) onBack();
        }}>← 返回咨询列表</button>
        <button type="button" disabled={busy} className="btn-ghost danger" onClick={() => void submit("delete")}>
          {action === "delete" ? "删除中…" : "删除草稿"}
        </button>
      </div>}
      {error?.action === "delete" && <p role="alert" className="form-msg error">{error.message}</p>}
      <h2>{draftId ? `编辑咨询草稿 #${draftId}` : "请律师了解我的情况"}</h2>
      {prefill && !draftId && <p className="case-notice">
        已整理案件标题、类别、案情和诉求。未附带材料、报告或联系信息。已尝试遮盖常见证件号和电话，仍请逐字检查姓名、住址等隐私。若类别不匹配，请重新选择。
      </p>}
      <p className="muted">当前为演示服务。发布后律师可按类别和地区查看咨询并认领，联系功能为模拟演示。请勿填写真实个人信息。</p>
      <p className="muted">律师认领前，可在「我的律师咨询」打开详情并撤回咨询。</p>
      <fieldset className="lawyer-form publish-fields" disabled={busy} onChangeCapture={() => {
        setDirty(true);
        setNotice("");
        setError(null);
      }}>
        <label>
          标题
          <input value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="如：拖欠工资两个月" />
          {title.length > 120 && <span className="field-error">请将标题缩短至 120 字以内。</span>}
        </label>
        <label>
          咨询类别
          <select value={scene} onChange={(e) => setScene(e.target.value)}>
            <option value="">请选择咨询类别</option>
            {scenes.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label>
          地区
          <input value={region} maxLength={64} onChange={(e) => setRegion(e.target.value)} placeholder="如：北京市朝阳区" />
        </label>
        <label>
          案情摘要
          <textarea
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            rows={prefill || savedDraft ? 8 : 4}
            maxLength={4000}
            placeholder="简要说明事实与诉求（勿填写敏感证件号）"
          />
          {summary.length > 4000 && <span className="field-error">请将摘要缩短至 4000 字以内。</span>}
        </label>
        <div className="draft-save">
          <p>只填标题（至少 2 字）即可保存。草稿不会进入律师广场。保存后会清空联系方式和授权选项，请自行检查正文中的姓名和地址。</p>
          <button type="button" className="btn-ghost" disabled={!canSave || (Boolean(draftId) && !dirty)}
            onClick={() => void submit("save")}>{action === "save" ? "保存中…" : "保存草稿"}</button>
          {notice && <p role="status">{notice}</p>}
          {error?.action === "save" && <p role="alert" className="form-msg error">{error.message}</p>}
        </div>
        <h3>发布前确认</h3>
        <label>
          联系方式（手机须 11 位；将脱敏存储）
          <input
            value={contact}
            maxLength={64}
            onChange={(e) => {
              const raw = e.target.value;
              // 纯数字按手机号限制 11 位
              setContact(/^\d*$/.test(raw) ? raw.slice(0, 11) : raw);
            }}
            placeholder="11 位手机号，或微信号"
            inputMode="tel"
          />
          {contact.trim() && contactIssue && (
            <span className="field-error">{contactIssue}</span>
          )}
          {contact.trim() && isCnMobile(contact) && (
            <span className="field-ok">手机号格式正确</span>
          )}
        </label>
        <label className="check-row">
          <input type="checkbox" checked={allowPush} onChange={(e) => setAllowPush(e.target.checked)} />
          允许主动向匹配的律师推送本次咨询（可选）
        </label>
        <label className="check-row">
          <input type="checkbox" checked={firmVisible} onChange={(e) => setFirmVisible(e.target.checked)} />
          允许认领律师所在律所成员查看（可选）
        </label>
        <label className="check-row">
          <input type="checkbox" checked={publishConsent} onChange={(e) => setPublishConsent(e.target.checked)} />
          同意向已认证律师展示标题、类别、地区、摘要和脱敏联系方式，认领后可将标题、类别和摘要转为其办案档案。待审核人员仅可查看类别和地区。（必选）
        </label>
        <button className="btn-primary" type="button" disabled={busy || !ready} onClick={() => void submit("publish")}>
          {action === "publish" ? "发布中…" : "确认发布咨询"}
        </button>
        {!ready && !busy && (
          <p className="muted">发布需填写标题（至少 2 字）、类别、摘要（至少 4 字）、地区（至少 2 字）和联系方式，并确认展示范围。</p>
        )}
        {error?.action === "publish" && <p role="alert" className="form-msg error">{error.message}</p>}
      </fieldset>
    </div>
  );
}

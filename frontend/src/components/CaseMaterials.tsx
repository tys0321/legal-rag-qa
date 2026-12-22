import { useState } from "react";
import { api } from "../api/client";
import type { MatterArtifact, MaterialPreview } from "../api/types";

interface Props {
  caseId: number;
  save: (entry: MatterArtifact) => void;
  onDirty: (value: boolean) => void;
}

export function MaterialData({ dates, amounts, ocr, truncated }: Partial<MaterialPreview>) {
  return (
    <div className="material-signals">
      <span>{ocr ? "图像文字识别" : "文本读取"}</span>
      {truncated && <strong>仅保留部分文字，请对照原件核实。</strong>}
      {dates?.length ? <p>识别日期　{dates.join("、")}</p> : null}
      {amounts?.length ? <p>识别金额　{amounts.join("、")}</p> : null}
    </div>
  );
}

export default function CaseMaterials({ caseId, save, onDirty }: Props) {
  const [preview, setPreview] = useState<MaterialPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [changed, setChanged] = useState(false);

  const upload = async (file: File) => {
    if (!/\.(txt|md|pdf|docx|png|jpe?g)$/i.test(file.name) || file.size > 10 * 1024 * 1024 || file.size === 0) {
      setErr("请选择支持的文件，文件不能为空或超过 10 MiB。");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      const result = await api.previewMaterial(caseId, file);
      setChanged(false);
      setPreview(result);
      onDirty(true);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "材料识别失败，请检查文件后重试。");
    } finally {
      setBusy(false);
    }
  };
  const confirm = async () => {
    if (!preview) return;
    setBusy(true);
    setErr("");
    const { title, ...payload } = preview;
    try {
      const entry = await api.addMatterArtifact(caseId, { title: title.trim(), kind: "evidence", payload });
      setPreview(null);
      onDirty(false);
      save(entry);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "保存失败，请检查材料。");
    } finally {
      setBusy(false);
    }
  };
  return (
    <fieldset className="case-doc-form" disabled={busy}>
      <h2>材料摘录</h2>
      <p>文件上传到本系统后在服务端本地识别，不发送给云端模型。请核对文字，确认后只保存摘录和识别信息。</p>
      {preview ? <>
        <label>材料名称
          <input value={preview.title} maxLength={200}
            onChange={(e) => setPreview({ ...preview, title: e.target.value })} />
        </label>
        <MaterialData {...preview} />
        {changed && <p>文字已修改，原先识别的日期与金额已清除。</p>}
        <label>核对摘录文字（{preview.text.length}/12000）
          <textarea rows={10} value={preview.text} maxLength={12000} onChange={(e) => {
            setChanged(true);
            setPreview({ ...preview, text: e.target.value, dates: [], amounts: [] });
          }} />
        </label>
        <div className="btn-row">
          <button className="btn-primary" type="button"
            disabled={!preview.title.trim() || !preview.text.trim() || preview.text.length > 12000 || preview.title.length > 200}
            onClick={() => void confirm()}>{busy ? "保存中…" : "确认保存摘录"}</button>
          <button type="button" className="btn-ghost" onClick={() => {
            if (changed && !window.confirm("放弃当前文字修改并重新选择材料吗？")) return;
            setPreview(null);
            setErr("");
            onDirty(false);
          }}>放弃并重新选择</button>
        </div>
      </> : (
        <label className="case-file">
          {busy ? "正在读取材料，请稍候…" : "选择文件并识别"}
          <input type="file" accept=".txt,.md,.pdf,.docx,.png,.jpg,.jpeg" onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void upload(file);
          }} />
          <span>TXT、MD、PDF、DOCX、PNG、JPG、JPEG · 单个文件不超过 10 MiB · 最多摘录 12000 字</span>
        </label>
      )}
      {err && <p role="alert" className="form-msg error">{err}</p>}
    </fieldset>
  );
}

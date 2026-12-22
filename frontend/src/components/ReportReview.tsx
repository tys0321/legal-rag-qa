import { useEffect, useRef, useState } from "react";
import type { MatterArtifact } from "../api/types";
import { compareReports } from "../utils/reportReview";
import { ConsultIcon } from "./ConsultArt";

interface Props {
  reports: MatterArtifact[];
  onRead: (id: number) => void;
}

const dateLabel = (report: MatterArtifact) => report.created_at.slice(0, 16).replace("T", " ");

export default function ReportReview({ reports, onRead }: Props) {
  const [comparing, setComparing] = useState(false);
  const latest = reports[0];
  if (!latest) return null;
  return (
    <div className="report-tools">
      <div className="report-info">
        <ConsultIcon name="templates" size={23} />
        <div><strong>已保存 {reports.length} 份报告</strong><small>最新生成于 {dateLabel(latest)}</small></div>
      </div>
      <div className="report-buttons">
        <button type="button" className="btn-primary" onClick={() => onRead(latest.id)}>查看最新报告</button>
        {reports.length > 1 && <button type="button" className="btn-ghost" onClick={() => setComparing(true)}>对比报告</button>}
      </div>
      {comparing && reports.length > 1 && <Comparison key={latest.id} reports={reports} onRead={onRead}
        onClose={() => setComparing(false)} />}
    </div>
  );
}

function Comparison({ reports, onRead, onClose }: Props & { onClose: () => void }) {
  const [selected, setSelected] = useState(reports[1].id);
  const [showAll, setShowAll] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const latest = reports[0];
  const older = reports.slice(1).find(r => r.id === selected) || reports[1];
  const rows = compareReports(older, latest);
  const count = rows.filter(row => row.changed).length;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  const finish = (id?: number) => {
    dialog.current?.close();
    onClose();
    if (id) onRead(id);
  };
  return (
    <dialog className="report-compare" aria-label="对比报告" ref={dialog}
      onCancel={e => { e.preventDefault(); finish(); }}>
      <header>
        <h2>对比报告</h2>
        <button type="button" className="btn-ghost" onClick={() => finish()}>关闭对比</button>
      </header>
      <div className="report-scroll" ref={body}>
        <p>对比在本机完成。措辞变化也会标出，请核对原报告。</p>
        <div className="report-pair">
          <label>较早报告
            <select aria-label="选择较早报告" value={older.id} onChange={e => {
              setSelected(Number(e.target.value));
              if (body.current) body.current.scrollTop = 0;
            }}>
              {reports.slice(1).map(r => <option key={r.id} value={r.id}>{dateLabel(r)} · #{r.id}</option>)}
            </select>
          </label>
          <div>最新报告<strong>{dateLabel(latest)} · #{latest.id}</strong></div>
        </div>
        <div className="report-filter">
          <strong role="status">{count ? count + " 项内容有变化" : "各项内容一致"}</strong>
          {count > 0 && count < rows.length && <label><input type="checkbox" checked={showAll}
            onChange={e => setShowAll(e.target.checked)} />显示相同项</label>}
        </div>
        {rows.map(row => (row.changed || showAll || !count) && <section key={row.title}>
          <h3>{row.title}{(showAll || !count) && <small>{row.changed ? "有变化" : "相同"}</small>}</h3>
          {row.changed && row.before === row.after && <p>引用摘录或效力信息有变化，请打开原报告核对。</p>}
          <div className={row.changed ? "report-pair" : ""}>
            {row.changed && <p><small>较早</small>{row.before || "未提供"}</p>}
            <p>{row.changed && <small>最新</small>}{row.after || "未提供"}</p>
          </div>
        </section>)}
      </div>
      <footer className="report-buttons">
        <button type="button" className="btn-ghost" onClick={() => finish(older.id)}>打开较早报告</button>
        <button type="button" className="btn-primary" onClick={() => finish(latest.id)}>打开最新报告</button>
      </footer>
    </dialog>
  );
}

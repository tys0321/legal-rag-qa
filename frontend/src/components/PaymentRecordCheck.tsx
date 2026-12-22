import { useState } from "react";
import { records, type RecordCheck } from "../utils/paymentRecord";

export default function PaymentRecordCheck({ check, onReply }: {
  check: RecordCheck;
  onReply?: (answer: string) => void;
}) {
  const [choice, setChoice] = useState<number>();
  const selected = check.selected ?? choice;
  const item = selected === undefined ? undefined : records[selected];
  return <section className="payment-record">
    {check.confirmed.length > 0 && <p>你前面提到，{check.confirmed.map(f =>
      f.includes("年") ? "入职" + f : f).join("，")}。</p>}
    {check.selected === undefined && <>
      <h3>这家单位的社保缴费记录是哪种情况？</h3>
      <div className="record-options">
        {records.map((record, i) => <button type="button" key={record.label}
          aria-pressed={choice === i} onClick={() => {
            setChoice(i);
            onReply?.("补充社保缴费情况：" + record.label);
          }}>{record.label}</button>)}
      </div>
    </>}
    {item && <div className="record-step" aria-live="polite">
      <strong>下一步可以这样核对</strong>
      <p>{item.step}</p>
      {selected !== 3 && <p>记录仍对不上时，可向参保地社保经办机构核实登记情况，并询问当地缴费问题的受理渠道。</p>}
    </div>}
    <p className="record-note">目前没有核实到足以判断个案的条文。请勿发送身份证号或完整缴费截图。</p>
    <div className="record-links">
      <a href="https://si.12333.gov.cn/" target="_blank" rel="noopener noreferrer">国家社会保险公共服务平台 ↗</a>
      <a href="https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_e81d115419b4463ebb59ec46467fb136.html"
        target="_blank" rel="noopener noreferrer">社会保险法第 58、63 条 ↗</a>
    </div>
  </section>;
}

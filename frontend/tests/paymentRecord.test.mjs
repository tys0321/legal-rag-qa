import test from "node:test";
import assert from "node:assert/strict";
import { paymentRecordCheck, records } from "../src/utils/paymentRecord.ts";

const user = content => ({ role: "user", content });
const slot = { role: "assistant", scene: "劳动用工", mode: "slot" };
const refused = { ...slot, mode: "slow", sources: [], answerSections: [{ kind: "notice", text: "未核实", source_refs: [] }] };
const turns = [user("老板不给交社保怎么办"), slot, user("A. 已签订书面劳动合同"), slot, user("A. 不足一年"), refused];

test("恢复社保旧会话后给出缴费记录追问，保留已选事实", () => {
  assert.deepEqual(paymentRecordCheck(turns, 5), {confirmed: ["已签订书面劳动合同", "不足一年"]});
  for (const [idx, entry] of records.entries()) {
    const messages = [...turns, user("补充社保缴费情况：" + entry.label), refused];
    assert.equal(paymentRecordCheck(messages, 7).selected, idx);
  }
});

test("有引用、存在其他有效追问、换题或高风险时不覆盖原回答", () => {
  for (const overrides of [{riskLevel: "L1"}, {sources: [{}]}, {mode: "risk_block"},
    {answerSections: [{ kind: "follow_up", text: "哪天入职？" }]}, {scene:"合同纠纷"}]) {
    assert.equal(paymentRecordCheck([...turns.slice(0, 5), {...refused, ...overrides}], 5), undefined);
  }
  for (const text of ["工资一直没发", "工伤社保怎么报", "社保卡怎么办理", "我已经查过社保记录，少缴了"]) {
    assert.equal(paymentRecordCheck([...turns, user(text), refused], 7), undefined);
  }
});

import type { ChatMessage } from "../api/types";

export const records = [
  { label: "入职至今都没查到缴费记录", step: "先核对参保地和单位全称，确认查询月份覆盖入职以来的时间。再向单位索取参保登记和缴费凭证，保留入职记录和工资流水。" },
  { label: "之前交过，后来有月份断缴", step: "列出最后一次正常缴费和首次缺失的月份，逐月对照工资条上的代扣情况，再请单位确认是否已申报或补缴。" },
  { label: "交过，但金额或险种不对", step: "把有疑问的月份、险种、缴费基数和工资条分开记录，向当地经办机构核对适用口径。不要只凭到账金额判断少缴。" },
  { label: "还没查过缴费记录", step: "可先在电子社保卡或国家社会保险公共服务平台查询个人社保权益记录。选择参保地和年份，核对养老保险缴费单位和月份。医保记录请另向参保地医保部门核对。" },
];

export type RecordCheck = { selected?: number; confirmed: string[] };

/** 恢复旧对话时只回看紧邻的引导轮次，避免把上个案件带入新答复。 */
export function paymentRecordCheck(messages: ChatMessage[], index: number): RecordCheck | undefined {
  const reply = messages[index];
  if (reply?.role !== "assistant" || reply.mode !== "slow" || reply.scene !== "劳动用工"
    || reply.error || reply.sources?.length || reply.riskLevel === "L1" || !reply.answerSections?.length
    || reply.answerSections.some(s => s.kind === "materials" ||
      (s.kind !== "notice" && s.kind !== "follow_up"))) return;
  const facts: string[] = [];
  for (let i = index - 1; i >= 0 && i >= index - 9; i -= 2) {
    if (messages[i].role !== "user") return;
    facts.unshift(messages[i].content);
    if (messages[i - 1]?.mode !== "slot" || messages[i - 1]?.scene !== reply.scene) break;
  }
  const question = facts[0] || "";
  if (!/社保|社会保险/.test(question) || /工伤|社保卡|灵活就业|城乡居民|第.{1,8}条|法条原文/.test(question)
    || !/交|缴|参保|买|办理|[上办]社保|缴费记录/.test(question)) return;
  if (reply.answerSections.some(s => s.kind === "follow_up" && !s.text.includes("社保缴费记录"))) return;
  const selected = records.findIndex(item => facts.some(f => f.includes(item.label)));
  const confirmed = facts.slice(1).map(f => f.replace(/^[A-C]\.\s*/, "")).filter(f =>
    ["已签订书面劳动合同", "未签订书面合同", "不足一年", "一至三年", "三年以上"].includes(f));
  if (selected >= 0) return { selected, confirmed };
  if (facts.some(f => /还没查|没查过|哪里查|怎么查/.test(f))) return { selected: 3, confirmed };
  if (facts.some(f => /断缴|少缴|漏缴|查询过|查过|缴费基数|查不到|没查到|记录显示|直接分析/.test(f))) return;
  return { confirmed };
}

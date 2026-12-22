import test from 'node:test';
import assert from 'node:assert/strict';
import { estimate, inputIssue } from '../src/utils/calculatorForm.ts';
import { paymentRecordCheck } from '../src/utils/paymentRecord.ts';

test('期限的单位按计算器显示，金额保留两位小数', () => {
  assert.equal(estimate({id: 'civil_limitation', total: 3}).value, '3 年');
  assert.equal(estimate({id: 'appeal_deadline', total: 15}).value, '15 日');
  assert.equal(estimate({id: 'wage', total: 20}).value, '¥ 20.00');
  const start = {key:'start_date', required:true};
  assert.ok(inputIssue(start, '2026-02-29'));
  assert.equal(inputIssue(start, '2024-02-29'), '');
  assert.ok(inputIssue({key:'days', type:'number'}, '0.5'));
});

test('旧记录补救只用于未解决的社保问题，不覆盖后端步骤或另一个问题', () => {
  const q = {role:'user',content:'老板不给我交社保怎么办？'};
  const note = {kind:'notice',text:'未核实'};
  const a = {role:'assistant',scene:'劳动用工',mode:'slow',answerSections:[note]};
  const slot = {...a,mode:'slot'};
  const messages = [q, slot, {role:'user',content:'A. 不足一年'}, a];
  assert.deepEqual(paymentRecordCheck(messages, 3)?.confirmed, ['不足一年']);
  assert.equal(paymentRecordCheck([q, {...a,answerSections:[note,{kind:'materials',text:'核对明细'}]}],1), undefined);
  assert.equal(paymentRecordCheck([q,a,{role:'user',content:'欠薪怎么办'},a],3), undefined);
  assert.equal(paymentRecordCheck([q,{...a,riskLevel:'L1'}],1), undefined);
});

import type { TemplateDetail, TemplateField, TemplateFillResult, TemplateSummary } from "../api/types";
import { looksLikePhoneField } from "./validation.ts";

export type TemplateValues = Record<string, string>;

export function findTemplates(items: TemplateSummary[], query: string, category: string) {
  const keywords = query.toLowerCase().trim().split(/\s+/);
  return items.filter(item => {
    if (category && item.category !== category) return false;
    const text = [item.name, item.category, item.description].join(" ").toLowerCase();
    return keywords.every(key => text.includes(key));
  });
}

export function groupFields(fields: TemplateField[]) {
  const groups = new Map<string, TemplateField[]>();
  for (const field of fields) {
    const name = field.group || "填写文书";
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name)!.push(field);
  }
  return Array.from(groups);
}

function validDate(text: string) {
  if (!/^(?:\d{4}-\d{2}-\d{2}|\d{4}\/\d{1,2}\/\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日)$/.test(text)) return false;
  const [year, month, day] = text.split(/[-/年月日]/).map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year && date.getUTCMonth() + 1 === month && date.getUTCDate() === day;
}

export function templateFieldError(field: TemplateField, value: string) {
  const text = value.trim();
  if (!text) return field.required ? "请填写" + field.label : "";
  if (field.key === "copies" && !/^[1-9]\d{0,2}$/.test(text)) return "请填写 1 至 999 之间的整数";
  if (/(^|_)(date|birth|deadline)$/.test(field.key) && !validDate(text)) return "请填写有效日期，例如 2026-05-01";
  if (field.key !== "merchant_contact" && looksLikePhoneField(field.key, field.label)) {
    const number = text.replace(/[\s()（）]/g, "").replace(/^\+86/, "");
    if (!/^(?:1[3-9]\d{9}|0\d{2,3}-?\d{7,8}(?:(?:-|转|分机|ext\.?|x|#)\d{1,8})?)$/i.test(number)) {
      return "请填写手机号或含区号的座机，可加分机号";
    }
  }
  return "";
}

export function canPrintTemplate(
  detail: TemplateDetail, result: TemplateFillResult, fields: TemplateValues,
  example: boolean, confirmed: boolean,
) {
  return !!(confirmed && !example && detail.printable && result.id === detail.id && result.print_text?.trim()
    && !result.missing_required?.length
    && detail.fields.every(field => !templateFieldError(field, fields[field.key] ?? "")));
}

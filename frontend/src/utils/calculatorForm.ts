import type { CalculatorDetail, CalculatorField, CalculatorRunResult } from "../api/types";

export function calculatorValues(detail: CalculatorDetail, draft: Record<string, string> = {}, wage?: string) {
  return Object.fromEntries(detail.fields.map(f => {
    const defaultValue = f.type === "select"
      ? (f.options.includes(f.placeholder) ? f.placeholder : f.options[0] || "否")
      : "";
    return [f.key, draft[f.key] ?? (f.key === "monthly_wage" && wage ? wage : defaultValue)];
  }));
}

export function inputIssue(field: CalculatorField, raw: string) {
  const value = raw.trim();
  if (!value) return field.required ? "请填写" + field.label : "";
  if (field.key === "start_date") {
    const date = new Date(value + "T00:00:00Z");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || !Number.isFinite(date.getTime()) ||
        date.toISOString().slice(0, 10) !== value) return "请填写真实存在的起算日，例如 2026-05-01";
  }
  if (field.type !== "number") return "";
  const n = Number(value);
  if (!Number.isFinite(n) || n < 0) return field.label + "须为非负数";
  if (["grade", "days", "years"].includes(field.key) && !Number.isSafeInteger(n))
    return field.label + "须为整数";
  if (field.key === "grade" && (n < 1 || n > 10)) return "请填写 1 至 10 之间的伤残等级";
  if (n === 0 && ["years", "monthly_wage", "workdays_per_month"].includes(field.key))
    return field.label + "须大于 0";
  return "";
}

// 历史数据也可能把期限标记为 CNY，按计算器类型显示和导出实际单位。
export function estimate(result: Pick<CalculatorRunResult, "id" | "total">) {
  if (result.id === "civil_limitation") return { label: "估算期限", value: result.total + " 年" };
  if (result.id === "appeal_deadline" || result.id === "detention_term")
    return { label: "估算期限", value: result.total + " 日" };
  return { label: "估算合计", value: "¥ " + result.total.toLocaleString("zh-CN", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  }) };
}

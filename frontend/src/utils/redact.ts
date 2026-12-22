/** 仅对常见格式作本地遮盖，发送前仍需本人核对。 */
export function redact(text: string): string {
  return text
    .replace(/(?<!\d)\d{6}[- ]?(?:\d{8}[- ]?\d{3}[\dXx]|\d{6}[- ]?\d{3})(?!\d)/g, "【证件号已隐藏】")
    .replace(/(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)/g, "【手机已隐藏】")
    .replace(/(?<!\d)0\d{2,3}[- ]?\d{7,8}(?!\d)/g, "【电话已隐藏】")
    .replace(/[\w.+-]+@[\w.-]+\.\w+/g, "【邮箱已隐藏】")
    .replace(/(?:微信号?|微讯号|QQ号?|联系方式|电话|手机号?)\s*[:：是为]?\s*[a-z0-9_-]{5,}/gi, "【联系方式已隐藏】");
}

export function consultationText(summary: string, claims: string): string {
  return [summary.trim() && "案情摘要\n" + summary.trim(), claims.trim() && "我的诉求\n" + claims.trim()]
    .filter(Boolean).join("\n\n");
}

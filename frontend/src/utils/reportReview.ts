import type { MatterArtifact } from "../api/types";

const text = (value: unknown) => typeof value === "string" ? value.trim().replace(/\r\n?/g, "\n") : "";

export function caseReports(caseId: number, entries: MatterArtifact[]) {
  return entries.filter(entry => entry.kind === "opinion" && entry.matter_id === caseId &&
    entry.ref_record_id == null && entry.payload && typeof entry.payload === "object")
    .sort((a, b) => b.id - a.id);
}

function sections({ payload }: MatterArtifact) {
  const questions = Array.isArray(payload.questions) ? payload.questions.map(text).filter(Boolean) : [];
  const references = Array.isArray(payload.sources) ? payload.sources.map((source, i) => {
    const fields = [text(source?.title), text(source?.article), text(source?.text),
      text(source?.effective_status), text(source?.effective_detail)];
    return {
      label: "[" + (i + 1) + "] " + ([fields[0], fields[1]].filter(Boolean).join(" ") || "标题待核实"),
      fields,
    };
  }) : [];
  return [
    { title: "用户陈述", value: text(payload.facts) },
    { title: "待核实事项", value: text(payload.gaps) },
    { title: "初步分析", value: text(payload.analysis) },
    { title: "下一步", value: text(payload.actions) },
    { title: "报告追问", value: questions.map((q, i) => (i + 1) + ". " + q).join("\n") },
    { title: "引用来源", value: references.map(r => r.label).join("\n"), detail: JSON.stringify(references) },
    { title: "风险提示", value: ["L1", "L2"].includes(text(payload.risk_level))
      ? "存在较高风险，请咨询专业人士。" : "未附高风险提示" },
  ];
}

export function compareReports(older: MatterArtifact, latest: MatterArtifact) {
  const before = sections(older);
  return sections(latest).map(({ title, value, detail }, i) => ({
    title, before: before[i].value, after: value,
    changed: before[i].value !== value || before[i].detail !== detail,
  }));
}

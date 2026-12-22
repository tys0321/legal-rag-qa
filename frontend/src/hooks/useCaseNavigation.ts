import { useEffect, useState } from "react";

export function useCaseNavigation() {
  const [archiveSession, setArchiveSession] = useState<string | null>(null);
  const [caseListVersion, setCaseListVersion] = useState(0);
  const [caseDirty, setCaseDirty] = useState(false);
  const confirmLeave = () => !caseDirty || window.confirm("有未保存的更改，确定放弃并离开吗？");
  const [lawyerMatter, setLawyerMatter] = useState<number | null>(null);
  useEffect(() => {
    if (!caseDirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [caseDirty]);
  function openCases(session: string | null = null) {
    setArchiveSession(session);
    setCaseListVersion(version => version + 1);
  }

  return {
    caseKey: archiveSession || `list-${caseListVersion}`,
    archiveSession, openCases, confirmLeave, setCaseDirty, lawyerMatter, setLawyerMatter,
  };
}

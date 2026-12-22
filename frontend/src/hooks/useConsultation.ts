import { useRef, useState } from "react";
import { useChat } from "./useChat";
import { useSessions } from "./useSessions";

export function useConsultation() {
  const chat = useChat();
  const { activeSessionId, busy, loadSession, messages, newSession } = chat;
  const sessions = useSessions();
  // 草稿只在当前用户的当前会话内保存，尝试切换失败时仍可继续编辑。
  const draft = useRef("");
  const [draftVersion, setDraftVersion] = useState(0);
  const resetDraft = () => {
    draft.current = "";
    setDraftVersion(v => v + 1);
  };

  const currentAnswer = [...messages].reverse().find((m) => m.role === "assistant" && !m.error);
  const canArchive = !!activeSessionId && !busy && !!currentAnswer && messages.some((m) =>
    m.role === "user" && m.content.trim() &&
    !/^(?:请根据已有信息直接分析|直接分析|跳过引导|跳过|你好|您好|谢谢|其他情况|[A-D])[。！!]*$/i.test(m.content.trim()),
  );
  const riskBanner = currentAnswer?.riskBanner;
  const selectSession = async (id: string) => {
    if (!id) {
      resetDraft();
      newSession();
      return true;
    }
    if (id === activeSessionId && busy) return true;
    const loaded = await loadSession(id);
    if (loaded && id !== activeSessionId) resetDraft();
    return loaded;
  };

  const startSession = (scene?: string) => {
    if (!scene || activeSessionId) resetDraft();
    newSession(scene);
    if (!scene) void sessions.refresh();
  };

  const currentSession = useRef(activeSessionId);
  currentSession.current = activeSessionId;
  const removeSession = async (id: string) => {
    try {
      await sessions.remove(id);
      if (id === currentSession.current) {
        resetDraft();
        newSession();
      }
    } catch {
      window.dispatchEvent(new CustomEvent("app:toast", {
        detail: { message: "会话删除失败，请稍后重试", type: "error" },
      }));
    }
  };

  return {
    chat, sessions: sessions.sessions, draft, draftVersion, canArchive, currentAnswer, riskBanner,
    selectSession, startSession, removeSession,
  };
}

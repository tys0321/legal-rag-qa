// 对话状态管理 hook：发送消息、切换历史会话、新建会话、槽位 ABCD

import { useCallback, useRef, useState } from "react";
import { api } from "../api/client";
import type { ChatMessage, ChatResponse, SlotOption } from "../api/types";

export interface SlotPromptState {
  key: string;
  prompt: string;
  options: SlotOption[];
}

export interface ChatController {
  messages: ChatMessage[];
  busy: boolean;
  activeSessionId: string | null;
  slotPrompt: SlotPromptState | null;
  selectedScene: string;
  send: (text: string, skipSlots?: boolean) => Promise<void>;
  loadSession: (sessionId: string) => Promise<boolean>;
  newSession: (scene?: string) => void;
  skipSlot: () => void;
  retry: () => void;
}

let seq = 0;
function nextId(): string {
  seq += 1;
  return `m${Date.now()}-${seq}`;
}

function pickSlotPrompt(
  needSlots?: { key: string; prompt: string; options?: SlotOption[] }[],
  waiting?: boolean,
): SlotPromptState | null {
  if (!waiting || !needSlots?.length) return null;
  const first = needSlots[0];
  const options =
    first.options && first.options.length > 0
      ? first.options
      : [
          { key: "A", label: "是" },
          { key: "B", label: "否" },
          { key: "C", label: "不确定" },
          { key: "D", label: "其他情况" },
        ];
  return { key: first.key, prompt: first.prompt, options };
}

function assistantFields(resp: Partial<ChatResponse>) {
  return {
    mode: resp.mode,
    answerSections: resp.answer_sections,
    sources: resp.sources ?? [],
    relatedCases: resp.related_cases ?? [],
    confidence: resp.confidence,
    riskLevel: resp.risk_level,
    riskBanner: resp.risk_banner,
    forceLawyerCta: resp.force_lawyer_cta,
    scene: resp.scene,
    needSlots: resp.need_slots,
    waitingForSlot: resp.waiting_for_slot,
  };
}

export function useChat(): ChatController {
  // 新建、切换会话后，迟到的请求不得覆盖当前咨询。
  const requestId = useRef(0);
  const pending = useRef<{ text: string; skip: boolean } | null>(null);
  const [selectedScene, setSelectedScene] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [slotPrompt, setSlotPrompt] = useState<SlotPromptState | null>(null);

  const send = useCallback(
    async (text: string, skipSlots = false) => {
      const trimmed = text.trim();
      if (!trimmed || busy) return;

      const current = ++requestId.current;
      const userMsg: ChatMessage = { id: nextId(), role: "user", content: trimmed };
      // 失败的发送没有形成有效问答，重试或改写时替换失败的临时消息。
      pending.current = null;
      setMessages((prev) => [...(prev[prev.length - 1]?.error ? prev.slice(0, -2) : prev), userMsg]);
      setBusy(true);
      setSlotPrompt(null);

      try {
        const resp = await api.chat({
          message: trimmed,
          session_id: activeSessionId,
          ...(selectedScene && { scene: selectedScene }),
          ...(skipSlots && { skip_slots: true }),
        });
        window.dispatchEvent(new CustomEvent("sessions:changed"));
        if (current !== requestId.current) return;
        setSelectedScene("");
        setActiveSessionId(resp.session_id);

        const aiMsg: ChatMessage = {
          id: nextId(),
          role: "assistant",
          content: resp.answer,
          ...assistantFields(resp),
          messageId: resp.message_id ?? null,
          feedback: null,
        };
        setMessages((prev) => [...prev, aiMsg]);
        setSlotPrompt(pickSlotPrompt(resp.need_slots, resp.waiting_for_slot));
      } catch (err) {
        if (current !== requestId.current) return;
        pending.current = { text: trimmed, skip: skipSlots };
        // 发送时已收起选项，失败后只显示重试和可编辑输入框。
        const aiMsg: ChatMessage = {
          id: nextId(),
          role: "assistant",
          content: `⚠️ ${err instanceof Error ? err.message : "请求失败"}`,
          error: true,
        };
        setMessages((prev) => [...prev, aiMsg]);
      } finally {
        if (current === requestId.current) setBusy(false);
      }
    },
    [busy, activeSessionId, selectedScene],
  );

  const loadSession = useCallback(async (sessionId: string) => {
    const current = ++requestId.current;
    setBusy(true);
    try {
      const data = await api.sessionMessages(sessionId);
      if (current !== requestId.current) return false;
      const loaded = (data.messages ?? []).map((m) => {
        const rawId = (m as { id?: number | string }).id;
        const numericId = typeof rawId === "number" ? rawId : Number(rawId);
        return {
          ...m,
          ...(m.role === "assistant" && m.metadata ? assistantFields(m.metadata) : {}),
          id: rawId != null ? String(rawId) : nextId(),
          messageId: Number.isFinite(numericId) ? numericId : null,
          feedback: null,
        } as ChatMessage;
      });
      const last = loaded[loaded.length - 1];
      setSelectedScene("");
      setSlotPrompt(last?.role === "assistant" ? pickSlotPrompt(last.needSlots, last.waitingForSlot) : null);
      setMessages(loaded);
      pending.current = null;
      setActiveSessionId(sessionId);
      return true;
    } catch {
      if (current === requestId.current) {
        window.dispatchEvent(new CustomEvent("app:toast", {
          detail: { message: "会话未能加载，请稍后重试", type: "error" },
        }));
      }
      return false;
    } finally {
      if (current === requestId.current) setBusy(false);
    }
  }, []);

  const newSession = useCallback((scene = "") => {
    requestId.current += 1;
    pending.current = null;
    setSelectedScene(scene);
    setBusy(false);
    setActiveSessionId(null);
    setMessages([]);
    setSlotPrompt(null);
  }, []);

  const skipSlot = useCallback(() => {
    if (activeSessionId && slotPrompt) void send("请根据已有信息直接分析", true);
  }, [send, activeSessionId, slotPrompt]);

  return {
    messages,
    busy,
    activeSessionId,
    slotPrompt,
    send,
    loadSession,
    newSession,
    selectedScene,
    skipSlot,
    retry: () => {
      const last = pending.current;
      if (!busy && last) void send(last.text, last.skip);
    },
  };
}

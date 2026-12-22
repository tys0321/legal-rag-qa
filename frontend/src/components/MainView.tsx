// 主界面：按 role 硬进用户版 / 律师版 / 管理后台（无版本切换）

import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { useAnswerScroll } from "../hooks/useAnswerScroll";
import { useCaseNavigation } from "../hooks/useCaseNavigation";
import { useConsultation } from "../hooks/useConsultation";
import { api, tokenStore } from "../api/client";
import Sidebar, { type NavItem } from "./Sidebar";
import MessageBubble from "./MessageBubble";
import { paymentRecordCheck } from "../utils/paymentRecord";
import InputBar from "./InputBar";
import { ConsultIcon, ConsultIllustration } from "./ConsultArt";
import "../styles/consult.css";
import SlotChoiceBar from "./SlotChoiceBar";
import DisclaimerModal from "./DisclaimerModal";
import LawyerApplyForm from "./LawyerApplyForm";
import LeadPlaza from "./LeadPlaza";
import LeadPublishForm from "./LeadPublishForm";
import MyLeadsPanel from "./MyLeadsPanel";
import MyMattersPanel from "./MyMattersPanel";
import LawsSearchPanel from "./LawsSearchPanel";
import CasesSearchPanel from "./CasesSearchPanel";
import ScenesCatalogPanel from "./ScenesCatalogPanel";
import TemplatesPanel from "./TemplatesPanel";
import CalculatorsPanel from "./CalculatorsPanel";
import type { LawyerProfile } from "../api/types";

const AdminPanel = lazy(() => import("./AdminPanel"));
const ProWorkbench = lazy(() => import("./ProWorkbench"));
const loadingPanel = <p role="status">正在加载工作台…</p>;

interface Props {
  userId: string;
  username: string;
  role: string;
  onLogout: () => void;
}

type Shell = "admin" | "pro" | "user";
type UserTab =
  | "chat"
  | "matters"
  | "scenes"
  | "laws"
  | "cases"
  | "templates"
  | "calculators"
  | "publish"
  | "my-leads"
  | "apply";

const PRO_ROLES = new Set(["lawyer", "judge", "prosecutor"]);

const mobileTabs: UserTab[] = ["chat", "matters", "publish", "my-leads"];
const legalTools: UserTab[] = ["laws", "cases", "templates", "calculators"];

const USER_NAV: NavItem[] = [
  { id: "chat", label: "智能咨询" },
  { id: "matters", label: "我的案件" },
  { id: "scenes", label: "按问题咨询" },
  { id: "laws", label: "法规检索" },
  { id: "cases", label: "类案参考" },
  { id: "templates", label: "文书模板" },
  { id: "calculators", label: "费用计算器" },
  { id: "publish", label: "找律师" },
  { id: "my-leads", label: "我的律师咨询" },
  { id: "apply", label: "职业认证" },
];

const LAWYER_NAV: NavItem[] = [
  { id: "ask", label: "问答" },
  { id: "matters", label: "案件工作台" },
  { id: "leads", label: "案源广场" },
  { id: "opinion", label: "意见书" },
  { id: "contracts", label: "合同审查" },
  { id: "laws", label: "法规" },
  { id: "cases", label: "类案" },
  { id: "templates", label: "文书" },
  { id: "calculators", label: "计算器" },
  { id: "firm", label: "律所" },
];

const JUDGE_NAV: NavItem[] = [
  { id: "ask", label: "问答" },
  { id: "matters", label: "案件" },
  { id: "docket", label: "争点说理" },
  { id: "cases", label: "类案" },
  { id: "laws", label: "法规" },
  { id: "templates", label: "文书" },
  { id: "calculators", label: "期限费用" },
];

const PROSECUTOR_NAV: NavItem[] = [
  { id: "ask", label: "问答" },
  { id: "matters", label: "案件" },
  { id: "elements", label: "构成要件" },
  { id: "review", label: "审查报告" },
  { id: "cases", label: "类案" },
  { id: "laws", label: "法规" },
  { id: "templates", label: "文书" },
  { id: "calculators", label: "期限" },
];

function resolveShell(role: string, lawyer: LawyerProfile | null): Shell {
  if (role === "admin") return "admin";
  if (
    PRO_ROLES.has(role) ||
    lawyer?.access === "approved" ||
    lawyer?.status === "approved"
  ) {
    return "pro";
  }
  return "user";
}

function professionLabel(role: string, profile: LawyerProfile | null): string {
  const p = (profile?.profession || role || "").toLowerCase();
  if (p === "judge") return "法官版";
  if (p === "prosecutor") return "检察官版";
  return "律师版";
}

function defaultProTab(role: string, profile: LawyerProfile | null): string {
  const p = (profile?.profession || role || "").toLowerCase();
  return p === "lawyer" ? "matters" : "ask";
}

export default function MainView({ userId, username, role: roleProp, onLogout }: Props) {
  void userId;
  const [role, setRole] = useState(roleProp);
  const [menuOpen, setMenuOpen] = useState(false);
  const {
    archiveSession, caseKey, openCases, confirmLeave, setCaseDirty, lawyerMatter, setLawyerMatter,
  } = useCaseNavigation();
  const [userTab, setUserTab] = useState<UserTab>("chat");
  const [proTab, setProTab] = useState(() => defaultProTab(roleProp, null));
  const [publishScene, setPublishScene] = useState("");
  const [toast, setToast] = useState<{ message: string; type: string } | null>(null);
  const [showDisclaimer, setShowDisclaimer] = useState(false);
  const [lawyer, setLawyer] = useState<LawyerProfile | null>(null);
  const [ready, setReady] = useState(false);

  const {
    chat, sessions, draft, draftVersion, canArchive, currentAnswer, riskBanner,
    selectSession, startSession, removeSession,
  } = useConsultation();
  const { messages, busy, activeSessionId, send, slotPrompt, skipSlot, selectedScene } = chat;

  const shell = resolveShell(role, lawyer);
  const design = shell === "user" ? new URLSearchParams(window.location.search).get("design") : null;
  const legalTheme = shell === "user" && design !== "ink" && design !== "classic";
  const visualPreview = design === "ink" || legalTheme;
  const consultationHome = legalTheme && userTab === "chat" && !messages.length;

  const proNav = useMemo(() => {
    const p = (lawyer?.profession || role || "").toLowerCase();
    if (p === "judge") return JUDGE_NAV;
    if (p === "prosecutor") return PROSECUTOR_NAV;
    return LAWYER_NAV;
  }, [lawyer?.profession, role]);

  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      setToast(detail);
      setTimeout(() => setToast(null), 4000);
    };
    window.addEventListener("app:toast", handler);
    return () => window.removeEventListener("app:toast", handler);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [u, lp] = await Promise.all([
          api.me().catch(() => null),
          api.lawyerStatus().catch(() => null),
        ]);
        if (cancelled) return;
        if (u) {
          setRole(u.role || roleProp);
          tokenStore.saveUser({
            username: u.username,
            user_id: u.id,
            role: u.role,
          });
          if (!u.disclaimer_acked) setShowDisclaimer(true);
        }
        if (lp) setLawyer(lp);
        setProTab(defaultProTab(u?.role || roleProp, lp));
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [roleProp]);

  const thread = useAnswerScroll<HTMLElement>(messages, busy, ready && shell === "user" && userTab === "chat");
  const focusComposer = () => {
    thread.current?.parentElement?.querySelector<HTMLTextAreaElement>(":scope > .input-area textarea")?.focus();
  };

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [menuOpen]);

  const goPublish = (scene?: string) => {
    setPublishScene(scene || selectedScene || currentAnswer?.scene || "");
    setUserTab("publish");
  };

  const ackDisclaimer = async () => {
    try {
      await api.disclaimerAck();
      setShowDisclaimer(false);
    } catch (e) {
      setToast({ message: e instanceof Error ? e.message : "确认失败", type: "error" });
    }
  };

  if (!ready) {
    return (
      <div className="app theme-lawfirm">
        <div className="welcome" style={{ margin: "auto" }}>
          <p>正在加载工作台…</p>
        </div>
      </div>
    );
  }

  const title =
    shell === "admin"
      ? "法行宝 · 运营控制台"
      : shell === "pro"
        ? `法律知识顾问 · ${professionLabel(role, lawyer)}`
        : USER_NAV.find((item) => item.id === userTab)?.label;
  const subtitle =
    shell === "admin"
      ? "认证审核 · 知识库 · 用户权限 · 问答质量"
      : shell === "pro"
        ? professionLabel(role, lawyer) === "律师版"
          ? "案源经营 · 意见书 · 合同审查"
          : "类案研究 · 法规检索 · 专业文书"
        : "";

  // 用户版 / 从业者：问答入口与会话历史常驻侧边栏，切到工作台后仍可点回「问答」
  const showSessions = shell === "pro" || shell === "user";

  const navItems = shell === "user" ? USER_NAV : shell === "pro" ? proNav : [];
  const activeNav = shell === "user" ? userTab : shell === "pro" ? proTab : undefined;
  const askNavId = shell === "user" ? "chat" : "ask";

  const navigate = (id: string) => {
    setMenuOpen(false);
    if (shell === "user" && id === userTab && (id === "publish" || id === "my-leads" || id === "templates")) return;
    if (!confirmLeave()) return;
    if (shell === "user" && id === "matters") openCases();
    if (shell === "user" && id === "publish") goPublish();
    else if (shell === "user") setUserTab(id as UserTab);
    else setProTab(id);
  };
  const shortcuts = (ids: UserTab[]) => ids.map(id => (
    <button key={id} type="button" data-go={id} aria-current={id === userTab ? "page" : undefined}
      onClick={() => navigate(id)}>
      <ConsultIcon name={id} size={22} />
      {id === "my-leads" ? "律师咨询记录" : USER_NAV.find(item => item.id === id)?.label}
    </button>
  ));

  return (
    <div className={`app theme-lawfirm ${shell === "user" ? "user-shell" : ""} ${visualPreview ? "visual-preview" : ""} ${legalTheme ? "legal-preview" : ""} ${menuOpen ? "menu-open" : ""}`}>
      {menuOpen && (
        <button type="button" className="menu-backdrop" aria-label="关闭菜单" onClick={() => setMenuOpen(false)} />
      )}
      {showDisclaimer && shell !== "admin" && (
        <DisclaimerModal onAck={() => void ackDisclaimer()} />
      )}
      {toast && <div className={`global-toast ${toast.type}`}>{toast.message}</div>}
      {shell !== "admin" && (
        <Sidebar
          visualPreview={visualPreview}
          sessions={showSessions ? sessions : []}
          activeId={showSessions ? activeSessionId : null}
          onSelectSession={(id) => {
            if (!confirmLeave()) return;
            if (shell === "user") setUserTab("chat");
            if (shell === "pro") setProTab("ask");
            setMenuOpen(false);
            void selectSession(id);
          }}
          onNewSession={() => {
            if (!confirmLeave()) return;
            setMenuOpen(false);
            if (shell === "user") setUserTab("chat");
            if (shell === "pro") setProTab("ask");
            startSession();
          }}
          onDeleteSession={(id) => void removeSession(id)}
          onLogout={() => { if (confirmLeave()) onLogout(); }}
          username={username}
          isAdmin={false}
          hideChats={false}
          showSessions={showSessions}
          askNavId={askNavId}
          shellLabel={
            shell === "pro" ? `${professionLabel(role, lawyer).replace("版", "")}工作台` : "法律知识问答"
          }
          navItems={navItems}
          activeNav={activeNav}
          onNavSelect={navigate}
        />
      )}

      <div className={`main-area ${shell === "admin" ? "main-area-admin" : ""} ${consultationHome ? "legal-home" : ""}`}>
        {shell !== "admin" && (
          <header className="topbar">
            <button type="button" className="menu-toggle btn-ghost" aria-label="菜单" aria-expanded={menuOpen}
              onClick={() => setMenuOpen(!menuOpen)}>
              {shell === "user" && <ConsultIcon name="menu" size={17} />}菜单
            </button>
            <div className="brand">
              <div>
                <h1>{consultationHome
                  ? <><span className="legal-brand">法律知识问答</span><span className="legal-crumb">咨询工作台</span></>
                  : design === "ink" && userTab === "matters" ? "个人档案" : title}</h1>
                {subtitle && <p className="subtitle">{subtitle}</p>}
              </div>
            </div>
            <div className="topbar-actions">
              <span className="stat-pill shell-pill">
                  {shell === "pro" ? professionLabel(role, lawyer) : legalTheme ? "个人版" : visualPreview ? "个人工作台" : "用户版"}
              </span>
            </div>
          </header>
        )}

        {shell === "admin" && (
          <div className="admin-shell">
            <Suspense fallback={loadingPanel}>
              <AdminPanel username={username} onLogout={onLogout} />
            </Suspense>
          </div>
        )}

        {shell === "pro" && (
          <main className={`chat-area lawyer-area tool-panel-shell ${proNav === LAWYER_NAV ? "counsel-area" : ""} ${proTab === "ask" ? "pro-conversation" : ""}`}>
            <div className="banner">
              ⚠️ AI 生成内容仅供参考，不构成正式法律意见。办案请以现行法规与个案事实为准。
            </div>
            <Suspense fallback={loadingPanel}>
              <ProWorkbench profile={lawyer} role={role} tab={proTab} chat={chat} navigation={{
                selectedId: lawyerMatter,
                onSelect: setLawyerMatter,
                onOpen: (id) => {
                  setLawyerMatter(id);
                  setProTab("matters");
                },
                onDirty: setCaseDirty,
              }} />
            </Suspense>
          </main>
        )}

        {shell === "user" && (
          <>
            <div className="banner">
              <ConsultIcon name="apply" size={15} />
              AI 生成内容仅供参考，不构成正式法律意见。具体案件请咨询专业法律人士。
            </div>
            {(lawyer?.status === "pending" || lawyer?.access === "pending_readonly") && (
              <div className="risk-banner warn">
                职业认证审核中：通过后本账号将自动进入对应从业者工作台（律师 / 法官 / 检察官）。
              </div>
            )}
            {userTab === "chat" && (
              <>
                {riskBanner && <div className="risk-banner danger">{riskBanner}</div>}
                <main ref={thread} className={`chat-area ${!messages.length ? "consult-start" : ""}`}>
                  {!messages.length && !busy && (
                    <section className="consult-welcome">
                      <div className="consult-intro">
                        <div>
                          {legalTheme ? <>
                            <h2>{selectedScene || "AI 法律咨询"}</h2>
                            <p>梳理案情，查找法律依据</p>
                          </> : <>
                            <h2>{selectedScene ? `说说你的${selectedScene}问题` : "你遇到了什么法律问题？"}</h2>
                            <p>{visualPreview ? <>说说你的经历，<span>一起梳理依据和下一步。</span></> : "说说发生了什么，我会帮你梳理事实、查找依据，理清下一步。"}</p>
                          </>}
                        </div>
                        {!visualPreview && <ConsultIllustration />}
                      </div>
                      <InputBar key={selectedScene + draftVersion} busy={busy} onSend={send} initial scene={selectedScene} visualPreview={visualPreview}
                        draft={legalTheme ? draft : undefined}
                        tools={legalTheme && <nav className="legal-tools" aria-label="法律工具">{shortcuts(legalTools)}</nav>}
                        onScenes={legalTheme ? () => navigate("scenes") : undefined} />
                      {!legalTheme && <div className="consult-links">
                        <button type="button" data-go="matters" onClick={() => {
                          openCases();
                          setUserTab("matters");
                        }}>
                          <ConsultIcon name="matters" />我的案件
                        </button>
                        <button type="button" data-go="scenes" onClick={() => setUserTab("scenes")}>
                          <ConsultIcon name="scenes" />
                          {selectedScene ? "更换咨询类别" : "按问题选择类别"}
                        </button>
                        <button type="button" data-go="publish" onClick={() => goPublish()}>
                          <ConsultIcon name="publish" />找律师
                        </button>
                      </div>}
                    </section>
                  )}
                  {messages.map((m, index) => (
                    <MessageBubble
                      key={m.id}
                      message={m}
                      recordCheck={index === messages.length - 1 ? paymentRecordCheck(messages, index) : undefined}
                      onRetry={!busy && index === messages.length - 1 ? chat.retry : undefined}
                      onReply={!busy && !slotPrompt && index === messages.length - 1 ? send : undefined}
                      suppressRiskBanner={m === currentAnswer && !!riskBanner}
                      onContinue={!busy && !slotPrompt && m === messages[messages.length - 1] ? focusComposer : undefined}
                      onPublishLead={(scene) => goPublish(scene)}
                    />
                  ))}
                  {slotPrompt && (
                    <SlotChoiceBar
                      key={activeSessionId}
                      busy={busy}
                      prompt={slotPrompt.prompt}
                      options={slotPrompt.options}
                      onChoose={(text) => void send(text)}
                      onSkip={skipSlot}
                      inline
                    />
                  )}
                  {canArchive && (
                    <div className="archive-link">
                      <span>整理案情、材料和待办，方便下次继续。</span>
                      <button type="button" className="btn-ghost" onClick={() => {
                        openCases(activeSessionId);
                        setUserTab("matters");
                      }}>保存为案件</button>
                    </div>
                  )}
                  {busy && (
                    <div className="msg ai">
                      <div className="avatar"><ConsultIcon name="scales" /></div>
                      <div className="bubble typing" role="status">正在处理…</div>
                    </div>
                  )}
                </main>
                {messages.length > 0 && !slotPrompt && (
                  <InputBar key={activeSessionId} busy={busy} onSend={send} draft={legalTheme ? draft : undefined} />
                )}
              </>
            )}
            {legalTheme && <nav className="legal-tabs" aria-label="快捷导航">{shortcuts(mobileTabs)}</nav>}
            {userTab === "matters" && (
              <main className="chat-area user-matters">
                <MyMattersPanel
                  key={caseKey}
                  sessionId={archiveSession}
                  onDirty={setCaseDirty}
                  onReturn={() => setUserTab("chat")}
                  onResume={async (id) => {
                    const ok = await selectSession(id);
                    if (ok) setUserTab((tab) => tab === "matters" ? "chat" : tab);
                    return ok;
                  }}
                />
              </main>
            )}
            {userTab === "scenes" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <ScenesCatalogPanel
                  onPickActive={(sceneId) => {
                    startSession(sceneId);
                    setUserTab("chat");
                  }}
                />
              </main>
            )}
            {userTab === "laws" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <LawsSearchPanel />
              </main>
            )}
            {userTab === "cases" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <CasesSearchPanel />
              </main>
            )}
            {userTab === "templates" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <TemplatesPanel onDirty={setCaseDirty} />
              </main>
            )}
            {userTab === "calculators" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <CalculatorsPanel />
              </main>
            )}
            {userTab === "publish" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <LeadPublishForm
                  defaultScene={publishScene}
                  onDirty={setCaseDirty}
                  onPublished={() => setUserTab("my-leads")}
                />
              </main>
            )}
            {userTab === "my-leads" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <MyLeadsPanel onDirty={setCaseDirty} />
              </main>
            )}
            {userTab === "apply" && (
              <main className="chat-area lawyer-area tool-panel-shell">
                <LawyerApplyForm
                  profile={lawyer}
                  onUpdated={(p) => {
                    setLawyer(p);
                    if (p.status === "approved" || p.access === "approved") {
                      const nextRole = (p.profession || "lawyer").toLowerCase();
                      setRole(nextRole);
                      setProTab(defaultProTab(nextRole, p));
                      tokenStore.saveUser({
                        username,
                        user_id: Number(userId) || 0,
                        role: nextRole,
                      });
                    }
                  }}
                />
                {lawyer?.status === "pending" && lawyer.profession === "lawyer" && (
                  <LeadPlaza key="pending" readonlyMode scope="plaza" />
                )}
              </main>
            )}
          </>
        )}
      </div>
    </div>
  );
}

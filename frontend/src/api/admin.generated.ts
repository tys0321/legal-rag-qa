// 由 python scripts/generate_admin_types.py 生成，请勿直接修改。

export interface AdminAccess {
  is_root: boolean;
  permissions: Array<string>;
  catalog: Array<AdminPermItem>;
}

export interface AdminUserList {
  users: Array<AdminUserItem>;
}

export interface DashboardData {
  summary: DashboardSummary;
  roles?: Array<RoleCount>;
  daily_messages?: Array<DayCount>;
  daily_sessions?: Array<DayCount>;
  daily_new_users?: Array<DayCount>;
  kb_categories?: Array<CategoryCount>;
}

export interface FeedbackDetail {
  id: number;
  message_id: number;
  user_id: number;
  username?: string;
  rating: string;
  comment?: string;
  created_at?: string;
  message_preview?: string;
  question_preview?: string;
  session_id?: string;
  question?: string;
  answer?: string;
}

export interface FeedbackItem {
  id: number;
  message_id: number;
  user_id: number;
  username?: string;
  rating: string;
  comment?: string;
  created_at?: string;
  message_preview?: string;
  question_preview?: string;
  session_id?: string;
}

export interface FeedbackListResult {
  total?: number;
  useful?: number;
  useless?: number;
  items?: Array<FeedbackItem>;
}

export interface SystemStatus {
  chat_model: string;
  embedding_model: string;
  embedding_dim: number;
  ocr_enabled: boolean;
  effective_status_enabled: boolean;
  vector_store: string;
  kb_source: string;
}

export interface AdminStats {
  user_count: number;
  session_count: number;
  message_count: number;
  doc_count: number;
  chunk_count: number;
}

export interface AdminPermItem {
  key: string;
  label: string;
}

export interface AdminUserItem {
  id: number;
  username: string;
  role: string;
  created_at: string;
  session_count?: number;
  message_count?: number;
  permissions?: Array<string>;
  is_root?: boolean;
}

export interface CategoryCount {
  name: string;
  docs: number;
  chunks: number;
}

export interface DashboardSummary {
  user_count: number;
  session_count: number;
  message_count: number;
  doc_count: number;
  chunk_count: number;
  lawyer_pending?: number;
  lawyer_approved?: number;
  feedback_total?: number;
  feedback_useful?: number;
  feedback_useless?: number;
  useful_rate?: number | null;
  avg_messages_per_session?: number;
}

export interface DayCount {
  date: string;
  count: number;
}

export interface RoleCount {
  role: string;
  count: number;
}

"""配置模块：从 .env 读取本机配置。Key 绝不进入前端/代码库。"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（backend/app/core/config.py → 上移四级到 legal-rag-qa/）
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    """应用配置，全部来自本机 .env。"""

    def __init__(self) -> None:
        # DeepSeek API（仅后端使用）
        self.deepseek_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
        self.deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        self.deepseek_chat_model: str = os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-chat")

        # 唯一超级管理员用户名（其余账号不得设为 admin）
        self.sole_admin_username: str = os.getenv("SOLE_ADMIN_USERNAME", "tys")

        # MySQL（任务书硬性要求）
        self.mysql_host: str = os.getenv("MYSQL_HOST", "127.0.0.1")
        self.mysql_port: int = int(os.getenv("MYSQL_PORT", "3306"))
        self.mysql_user: str = os.getenv("MYSQL_USER", "legal")
        self.mysql_password: str = os.getenv("MYSQL_PASSWORD", "legal_pass")
        self.mysql_database: str = os.getenv("MYSQL_DATABASE", "legal_rag")

        # get_store() 目前只实现本地 NumPy 索引，兼容旧环境的配置诊断。
        self.requested_vector_backend = os.getenv("VECTOR_BACKEND", "local").strip().lower()
        self.vector_backend = "local"
        self.qdrant_url: str = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
        self.qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "legal_chunks")

        # 知识库
        self.kb_source_dir: Path = Path(os.getenv("KB_SOURCE_DIR", PROJECT_ROOT / "data" / "kb"))
        self.vector_store_dir: Path = Path(os.getenv("VECTOR_STORE_DIR", PROJECT_ROOT / "data" / "vectorstore"))
        library = os.getenv("LAW_LIBRARY_DB", "").strip()
        self.library_db = Path(library) if library else None
        self.upload_dir: Path = PROJECT_ROOT / "data" / "uploads"

        # OCR（Phase 2）
        self.ocr_enabled: bool = os.getenv("OCR_ENABLED", "true").lower() in ("1", "true", "yes")
        self.ocr_lang: str = os.getenv("OCR_LANG", "ch")

        # 法规时效（Phase 2）
        self.effective_status_enabled: bool = os.getenv("EFFECTIVE_STATUS_ENABLED", "true").lower() in (
            "1",
            "true",
            "yes",
        )

        # 检索参数
        self.embedding_model: str = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
        self.retrieve_top_k: int = int(os.getenv("RETRIEVE_TOP_K", "4"))
        self.chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
        self.chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "60"))
        self.min_score: float = float(os.getenv("MIN_SCORE", "0.30"))
        # 送入 LLM 的单条检索摘录上限（字符），过长会显著拖慢生成
        self.context_snip_chars: int = int(os.getenv("CONTEXT_SNIP_CHARS", "420"))
        self.related_cases_top_k: int = int(os.getenv("RELATED_CASES_TOP_K", "2"))

        # 混合检索 / 重排 / 自批评（M1）
        self.hybrid_candidate_k: int = int(os.getenv("HYBRID_CANDIDATE_K", "16"))
        self.rrf_weight_article: float = float(os.getenv("RRF_WEIGHT_ARTICLE", "1.2"))
        self.rrf_weight_dense: float = float(os.getenv("RRF_WEIGHT_DENSE", "1.0"))
        self.rrf_weight_bm25: float = float(os.getenv("RRF_WEIGHT_BM25", "1.0"))
        self.rerank_mode: str = os.getenv("RERANK_MODE", "heuristic")  # heuristic|llm|cross_encoder
        self.rerank_model: str = os.getenv("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
        # 默认关闭二次 LLM 自批评（会接近翻倍时延）；需要质检时再开
        self.critic_enabled: bool = os.getenv("CRITIC_ENABLED", "false").lower() in ("1", "true", "yes")
        self.confidence_high_threshold: float = float(os.getenv("CONFIDENCE_HIGH_THRESHOLD", "3.0"))
        self.confidence_mid_threshold: float = float(os.getenv("CONFIDENCE_MID_THRESHOLD", "1.0"))

        # 风险分级（M2）：L2 重大财产阈值（元），默认 50 万
        self.risk_l2_amount_yuan: float = float(os.getenv("RISK_L2_AMOUNT_YUAN", "500000"))
        self.slot_guidance_enabled: bool = os.getenv("SLOT_GUIDANCE_ENABLED", "true").lower() in (
            "1",
            "true",
            "yes",
        )

        # 会话
        self.session_dir: Path = PROJECT_ROOT / "data" / "sessions"
        self.max_history_rounds: int = int(os.getenv("MAX_HISTORY_ROUNDS", "12"))

    def ensure_dirs(self) -> None:
        self.vector_store_dir.mkdir(parents=True, exist_ok=True)
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()

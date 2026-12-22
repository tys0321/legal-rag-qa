"""FastAPI 应用入口：组装路由、统一异常处理、托管前端构建产物。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.admin_api import router as admin_router
from app.api.auth_api import router as auth_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.lawyer_api import router as lawyer_router
from app.api.firms_api import router as firms_router
from app.api.leads_api import router as leads_router
from app.api.opinions_api import router as opinions_router
from app.api.scenes_api import router as scenes_router
from app.api.search_api import router as search_router
from app.api.sessions_api import router as sessions_router
from app.api.templates_api import router as templates_router
from app.api.calculators_api import router as calculators_router
from app.api.contracts_api import router as contracts_router
from app.api.records_api import router as records_router
from app.api.export_api import router as export_router
from app.api.matters_api import router as matters_router
from app.api.elements_api import router as elements_router
from app.core.config import PROJECT_ROOT, settings
from app.core.errors import AppError
from app.core.logging import setup_logging
from app.repositories import database as db

logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(application: FastAPI):
    """只在启动服务时初始化运行目录和数据库，导入路由无需连接 MySQL。"""
    setup_logging(log_dir=PROJECT_ROOT / "data" / "logs")
    settings.ensure_dirs()
    if settings.requested_vector_backend != settings.vector_backend:
        logger.warning("当前仅支持本地索引，已忽略 VECTOR_BACKEND=%s", settings.requested_vector_backend)
    application.state.schema_ready = False
    try:
        db.init_db()
    except Exception as exc:
        logger.error("MySQL 初始化失败: %s", exc)
    else:
        application.state.schema_ready = True
    yield


app = FastAPI(
    lifespan=lifespan,
    title="法律知识问答助手 API",
    description="基于 RAG 的法律知识问答系统：快慢分流、引用溯源、多轮对话。业务库：MySQL。",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(documents_router)
app.include_router(sessions_router)
app.include_router(admin_router)
app.include_router(lawyer_router)
app.include_router(leads_router)
app.include_router(firms_router)
app.include_router(search_router)
app.include_router(scenes_router)
app.include_router(opinions_router)
app.include_router(templates_router)
app.include_router(calculators_router)
app.include_router(contracts_router)
app.include_router(records_router)
app.include_router(export_router)
app.include_router(matters_router)
app.include_router(elements_router)


@app.get("/api/ready")
def readiness(request: Request) -> JSONResponse:
    """供容器探针使用，初始化失败或数据库不可达时返回 503。"""
    ready = getattr(request.app.state, "schema_ready", False) and db.ping()
    return JSONResponse({"ready": ready}, status_code=200 if ready else 503)


@app.get("/api/health")
def health(request: Request) -> dict:
    """仅公开运行状态，不包含数据库地址或知识库路径。"""
    mysql_ok = db.ping()
    schema_ready = getattr(request.app.state, "schema_ready", False)
    return {
        "status": "ok" if mysql_ok and schema_ready else "degraded",
        "schema_ready": schema_ready,
        "mysql": mysql_ok,
        "vector_backend": settings.vector_backend,
        "max_history_rounds": settings.max_history_rounds,
    }


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.message})


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常: %s", exc)
    return JSONResponse(status_code=500, content={"error": "服务器内部错误"})


# ---------- 前端托管（Vite 构建产物） ----------
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@app.get("/")
def index():
    index_path = FRONTEND_DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return JSONResponse(
        {
            "name": "legal-rag-qa",
            "message": "前端尚未构建。开发请访问 Vite 或先执行 frontend build。",
            "docs": "/docs",
            "health": "/api/health",
        }
    )


_assets = FRONTEND_DIST / "assets"
if _assets.exists():
    app.mount("/assets", StaticFiles(directory=_assets), name="assets")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)

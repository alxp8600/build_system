"""FastAPI entrypoint"""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from .config import get_settings
from .db import engine, SessionLocal
from .models import Base, User
from .security import hash_password
from .routers import auth, builds, logs, dumps, admin

settings = get_settings()
logger = logging.getLogger("portal")
logging.basicConfig(level=logging.INFO if not settings.debug else logging.DEBUG)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # 初始化 admin
    async with SessionLocal() as s:
        exist = (await s.execute(select(User).where(User.email == "admin@local"))).scalar_one_or_none()
        if not exist:
            s.add(User(email="admin@local", name="admin", role="admin",
                       password_hash=hash_password("admin123"), active=True))
            await s.commit()
            logger.warning("default admin created: admin@local / admin123  — please change ASAP!")
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-SHA256", "X-Size"],
)


@app.exception_handler(Exception)
async def _global_err(_: Request, exc: Exception):
    logger.exception("unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"error": str(exc)})


@app.get("/health")
async def health():
    return {"ok": True, "name": settings.app_name, "env": settings.env}


app.include_router(auth.router)
app.include_router(builds.router)
app.include_router(logs.router)
app.include_router(dumps.router)
app.include_router(admin.router)


# Prometheus（可选）
try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")
except Exception:
    pass


# 前端静态资源（构建后）
try:
    app.mount("/", StaticFiles(directory="/app/web", html=True), name="web")
except Exception:
    pass
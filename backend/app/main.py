from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .db import Base, engine
from .routers.auth import r as auth_router
from .routers.core import r as core_router
from .services import rag
from .services.health import capabilities
from .config import settings

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(bind=engine)
    rag.init()
    yield


app = FastAPI(title='CareerPilot AI', version='2.0.0', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in settings.cors_origins.split(',') if origin.strip()], allow_credentials=True, allow_methods=['*'], allow_headers=['*'])
app.include_router(auth_router)
app.include_router(core_router)


@app.get('/health')
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text('SELECT 1'))
        database_ok = True
    except Exception:
        database_ok = False
    checks = capabilities(database_ok, rag.store is not None, settings.ollama_base_url, settings.ollama_model)
    return JSONResponse(status_code=200 if database_ok else 503, content={
        'status': 'ok' if database_ok else 'unavailable',
        'service': 'careerpilot-ai', 'version': '2.0.0',
        'capabilities': checks,
    })

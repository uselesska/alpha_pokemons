"""Внутренний HTTP API (contracts/internal-api)."""

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from radar_ai.config import get_settings

app = FastAPI(title="radar-ai", version="0.1.0")


@app.get("/health")
async def health() -> JSONResponse:
    """Healthcheck для docker-compose: 200 только если доступна БД."""
    try:
        async with await psycopg.AsyncConnection.connect(get_settings().database_url, connect_timeout=2) as conn:
            await conn.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "db unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})

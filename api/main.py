"""
gaia-acquisition — FastAPI app  (v0.6.0)
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config import settings
from db import init_db, close_db
from routers import (
    auth, admin, datasources, data_policy,
    dataexport, live_settings, system_status, summary_export, influx_inspect,
    api_live,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────────────────────────────────
    await init_db()
    app.state.influx_url         = settings.influxdb_url
    app.state.influx_token       = settings.influxdb_token
    app.state.influx_org         = settings.influxdb_org
    app.state.influx_bucket_live = settings.influxdb_bucket_live
    app.state.influx_bucket_raw  = settings.influxdb_bucket_raw

    # Start aggregator scheduler as background task.
    # Imported here (not at module level) because aggregator_runner.py is a
    # bind-mount and may be modified in the field without a rebuild.
    from services.aggregator_runner import aggregator_loop
    _agg_task = asyncio.create_task(aggregator_loop(app.state))

    yield

    # ── Shutdown ─────────────────────────────────────────────────────────
    _agg_task.cancel()
    try:
        await _agg_task
    except asyncio.CancelledError:
        pass
    await close_db()


app = FastAPI(
    title="Gaia Acquisition",
    docs_url="/api/docs" if settings.debug else None,
    redoc_url=None,
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(datasources.router)
app.include_router(data_policy.router)
app.include_router(dataexport.router)
app.include_router(summary_export.router)
app.include_router(live_settings.router)
app.include_router(system_status.router)
app.include_router(influx_inspect.router)
app.include_router(api_live.router)


@app.get("/health")
async def health():
    return {"status": "ok", "stack": "acquisition"}


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    from auth import get_current_user
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login")
    return RedirectResponse("/system-status")

"""Run with: python -m action_trade"""
import base64
import contextlib
import logging
import os
import pathlib
import secrets
import sys
import threading

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .service import MARKETS, TIMEFRAMES, Service
from .store import clock

WEB = pathlib.Path(__file__).with_name("web")


def create_app(service, password=None, start=True):
    @contextlib.asynccontextmanager
    async def life(app):
        if start: threading.Thread(target=service.run, daemon=True).start()
        yield
        service.stop.set()

    app = FastAPI(title="Action Trade", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(GZipMiddleware)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if password:
            given = request.headers.get("authorization", "")
            want = "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()
            if not secrets.compare_digest(given.encode(), want.encode()):
                return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Action Trade"'})
        # A browser cannot add this header from another site, so other sites cannot change settings
        if request.method != "GET" and request.headers.get("x-app") != "action-trade": return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/state")
    def state(rev: str = ""):
        view = service.view
        if not view: return JSONResponse(dict(loading=True, error=service.error), 503)
        view = {**view, "settings": service.settings, "error": service.error, "now": int(clock())}
        if rev == view["rev"]: view.pop("trades")  # the page already has them
        return view

    @app.get("/api/prices")
    def prices(): return service.prices()

    @app.get("/api/history")
    def history(): return FileResponse(WEB.parent / "history.json")

    @app.post("/api/settings")
    async def settings(request: Request):
        try: return service.change_settings(await request.json())
        except (ValueError, TypeError, AttributeError) as e: raise HTTPException(422, str(e))

    @app.post("/api/test-alert")
    def test_alert(): return dict(sent=service.send("Action Trade: test message. Alerts are working."))

    @app.get("/api/candles/{symbol}/{tf}")
    def candles(symbol: str, tf: str):
        if symbol not in MARKETS or tf not in TIMEFRAMES: raise HTTPException(404)
        if symbol not in service.computed: raise HTTPException(503)
        return service.candles(symbol, tf)

    @app.get("/health")
    def health():
        ok = bool(service.view.get("healthy")) and not service.view.get("expired") and not service.error
        return JSONResponse(dict(ok=ok, data_until=service.view.get("data_until")), 200 if ok else 503)

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host, password = os.getenv("HOST", "127.0.0.1"), os.getenv("APP_PASSWORD")
    if host not in ("127.0.0.1", "localhost") and not password:
        sys.exit("Set APP_PASSWORD before opening the app to other machines.")
    folder = pathlib.Path(os.getenv("DATA_DIR", "data")); folder.mkdir(parents=True, exist_ok=True)
    uvicorn.run(create_app(Service(folder / "market.db"), password), host=host, port=int(os.getenv("PORT", "8000")), log_level="warning")

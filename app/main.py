"""Entrypoint for the single-worker demonstration API."""
import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent import InferenceTimeout, InvalidCall, route
from .mail import check_smtp
from .preview import NO_STORE, Preview, get_preview, issue
from .schema import Receipt, Ticket
from .settings import Settings

log = logging.getLogger("uvicorn.error")
PANEL = Path(__file__).parent / "static" / "index.html"


def create_app(settings: Settings | None = None, transport=None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        app.state.busy = asyncio.Lock()
        app.state.preview_key = secrets.token_bytes(32)
        async with (
            httpx.AsyncClient(base_url=config.ollama_url, transport=transport, trust_env=False,
                              timeout=httpx.Timeout(config.inference_timeout, connect=3)) as client,
            httpx.AsyncClient(base_url=config.mailpit_url, transport=transport, trust_env=False,
                              timeout=2) as mailbox,
        ):
            app.state.client = client
            app.state.mailbox = mailbox
            yield

    app = FastAPI(title="AI Message Router", version="0.6.0", lifespan=lifespan,
                  description="Po przyjęciu przez SMTP wiadomość można obejrzeć w Mailpit.",
                  docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json",
                  redoc_url=None, swagger_ui_oauth2_redirect_url=None)

    app.mount("/static", StaticFiles(directory=PANEL.parent), name="static")

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # Don't echo back the sender or the body in a validation error.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
        ]})

    @app.get("/", include_in_schema=False)
    async def home():
        return FileResponse(PANEL, headers=NO_STORE)

    @app.get("/health", tags=["Stan"])
    async def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["Stan"], responses={503: {"description": "Brak modelu lub SMTP"}})
    async def ready():
        try:
            async with asyncio.timeout(6):
                result, smtp_ready = await asyncio.gather(
                    app.state.client.post("/api/show", json={"model": config.model}, timeout=4),
                    asyncio.to_thread(check_smtp, config))
                metadata = result.raise_for_status().json()
                if smtp_ready and isinstance(metadata, dict) and "tools" in (metadata.get("capabilities") or []):
                    return {"status": "ready", "model": config.model}
        except (httpx.HTTPError, OSError, ValueError):
            pass
        raise HTTPException(503, "Model lub serwer pocztowy nie jest gotowy.")

    @app.post("/api/v1/messages", response_model=Receipt, tags=["Zgłoszenia"],
              summary="Przekaż zgłoszenie do działu wybranego przez agenta",
              responses={429: {"description": "Trwa przetwarzanie innego zgłoszenia"},
                         502: {"description": "Błędne wywołanie narzędzia"},
                         503: {"description": "Ollama lub SMTP niedostępne"},
                         504: {"description": "Przekroczony czas analizy"}})
    async def submit(ticket: Ticket, response: Response,
                     x_demo_preview: str | None = Header(default=None, description=(
                         "Wartość 1 dodaje do potwierdzenia nagłówek X-Preview-Token. "
                         "Przechowuj go wyłącznie w pamięci na czas podglądu."))):
        if app.state.busy.locked():
            raise HTTPException(429, "Trwa analiza innej wiadomości.", headers={"Retry-After": "5"})
        async with app.state.busy:
            request_id = uuid4()
            started = time.monotonic()
            try:
                args, recipient = await route(app.state.client, config, ticket, request_id)
            except InvalidCall:
                raise HTTPException(502, "Model nie wywołał poprawnie narzędzia.") from None
            except InferenceTimeout:
                raise HTTPException(504, "Przekroczono czas oczekiwania na model.") from None
            except httpx.HTTPError:
                raise HTTPException(503, "Usługa modelu jest niedostępna.") from None
            except OSError:
                log.warning("id=%s smtp=unconfirmed", request_id)
                raise HTTPException(503, f"Brak potwierdzenia SMTP. Sprawdź w Mailpit ID {request_id}.") from None
            elapsed = round((time.monotonic() - started) * 1000)
            log.info("id=%s smtp=accepted ms=%d", request_id, elapsed)
            if x_demo_preview == "1":
                response.headers.update(NO_STORE)
                response.headers["X-Preview-Token"] = issue(
                    app.state.preview_key, config.preview_ttl, str(request_id), recipient, ticket)
            return Receipt(request_id=request_id, department=args.department, recipient=recipient,
                           processing_time_ms=elapsed, model=config.model)

    @app.get("/api/v1/messages/{request_id}/preview", response_model=Preview, tags=["Zgłoszenia"],
             summary="Odczytaj i zweryfikuj własną wiadomość z Mailpita",
             responses={404: {"description": "Brak uprawnienia lub upłynął czas podglądu"},
                        409: {"description": "Duplikat albo niezgodność dostarczonej wiadomości"},
                        503: {"description": "Oczekiwanie na wiadomość lub problem z Mailpitem"}})
    async def preview(request_id: str, response: Response,
                      x_preview_token: str | None = Header(default=None, description=(
                          "Token przekazany w odpowiedzi na POST. Domyślnie ważny 10 minut lub do restartu API."))):
        response.headers.update(NO_STORE)
        return await get_preview(app.state.mailbox, request_id, app.state.preview_key, x_preview_token or "")

    return app


app = create_app()

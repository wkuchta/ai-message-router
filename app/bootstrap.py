"""One-shot Compose service. Only pull weights on the first run."""
import os
import time

import httpx

from .agent import InvalidCall, chat_payload, parse_call
from .mail import check_smtp
from .settings import Settings


WARMUP_MESSAGE = "W której sali odbędzie się spotkanie zespołu?"


def warmup(settings: Settings, client: httpx.Client) -> None:
    """Prime the chat prompt cache. Validate the response, never execute a tool."""
    started = time.monotonic()
    deadline = started + 180
    result = "error"
    try:
        for retry in (False, True):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("Przekroczono czas rozgrzewania modelu.")
            payload = chat_payload(settings, WARMUP_MESSAGE, retry=retry)
            response = client.post("/api/chat", json=payload, timeout=remaining)
            response.raise_for_status()
            try:
                parse_call(response.json())
            except ValueError:
                if retry:
                    raise RuntimeError("Niepoprawny JSON podczas rozgrzewania modelu.") from None
            except InvalidCall as exc:
                if retry:
                    if str(exc) in ("incomplete", "interrupted", "length", "role"):
                        raise RuntimeError("Niekompletna odpowiedź podczas rozgrzewania modelu.") from None
                    # A complete response without a usable call still warms the cache.
                    # Every real decision must pass strict validation before SMTP.
                    result = "tool_invalid"
            else:
                result = "valid"
                break
    finally:
        elapsed = round((time.monotonic() - started) * 1000)
        print(f"WARMUP result={result} ms={elapsed}", flush=True)


def initialize(settings: Settings, client: httpx.Client):
    model = {"model": settings.model}
    info = client.post("/api/show", json=model)
    if info.status_code == 404:
        print(f"Pobieranie {settings.model} do wolumenu Ollamy...", flush=True)
        result = client.post("/api/pull", json={**model, "stream": False}, timeout=1800)
        if result.raise_for_status().json().get("status") != "success":
            raise RuntimeError("Pobranie wag nie powiodło się.")
        info = client.post("/api/show", json=model)
    metadata = info.raise_for_status().json()
    if "tools" not in metadata.get("capabilities", []):
        raise RuntimeError("Model nie zgłasza obsługi wywołań narzędzi.")
    if os.getenv("ROUTER_WARMUP", "1") == "0":
        print("Ładowanie modelu do pamięci...", flush=True)
        response = client.post("/api/generate", json={
            **model, "prompt": "", "stream": False, "keep_alive": "10m", "options": settings.options,
        }, timeout=180)
        if not response.raise_for_status().json().get("done"):
            raise RuntimeError("Nie udało się załadować modelu.")
        print("WARMUP result=disabled ms=0", flush=True)
    else:
        warmup(settings, client)
    for _ in range(20):
        try:
            if check_smtp(settings):
                print("Model i SMTP są gotowe.", flush=True)
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Mailpit nie odpowiada na SMTP.")


if __name__ == "__main__":
    config = Settings()
    with httpx.Client(base_url=config.ollama_url, timeout=15, trust_env=False) as http:
        initialize(config, http)

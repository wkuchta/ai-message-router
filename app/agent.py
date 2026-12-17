"""One Ollama tool call, one validated action, no extra model turn after delivery."""
import asyncio
import logging
from uuid import UUID

import httpx
from pydantic import ValidationError

from .mail import send_email
from .prompts import CORRECTION, POLICY, TOOL_DESCRIPTION, VARIANT, WRAPPED, ticket_input
from .schema import SendEmailArgs, Ticket
from .settings import Settings

log = logging.getLogger("uvicorn.error")

TOOL = {
    "type": "function",
    "function": {
        "name": "send_email",
        "description": TOOL_DESCRIPTION,
        "parameters": SendEmailArgs.model_json_schema(),
    },
}


class InferenceTimeout(Exception):
    """The time budget for the entire model interaction expired."""


class InvalidCall(Exception):
    """No unambiguous, authorized function call was produced."""


def parse_call(reply: dict) -> SendEmailArgs:
    if not isinstance(reply, dict) or reply.get("done") is not True:
        raise InvalidCall("incomplete")
    if reply.get("done_reason") not in (None, "stop"):
        raise InvalidCall("length" if reply.get("done_reason") == "length" else "interrupted")
    message = reply.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise InvalidCall("role")
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise InvalidCall("empty" if not calls else "ambiguous")
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("name") != "send_email":
        raise InvalidCall("function")
    try:
        return SendEmailArgs.model_validate(function.get("arguments"))
    except ValidationError as exc:
        raise InvalidCall("arguments") from exc


def chat_payload(settings: Settings, message: str, retry: bool = False) -> dict:
    """One template for the startup probe and live classification."""
    prompt = POLICY
    if retry and VARIANT not in WRAPPED:
        prompt += CORRECTION
    options = settings.options
    if VARIANT in ("en-v2", *WRAPPED):
        options = {**options, "num_predict": 128}
    payload = {
        "model": settings.model,
        "stream": False,
        "keep_alive": "10m",
        "options": options,
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": ticket_input(message, VARIANT, retry)}],
        "tools": [TOOL],
    }
    if settings.model not in ("qwen2.5:3b", "qwen3:4b-instruct"):
        payload["think"] = False
    return payload


async def decide(client: httpx.AsyncClient, settings: Settings, message: str) -> SendEmailArgs:
    for attempt in range(2):
        payload = chat_payload(settings, message, retry=bool(attempt))
        response = await client.post("/api/chat", json=payload)
        response.raise_for_status()
        reply = None
        try:
            reply = response.json()
            args = parse_call(reply)
        except (ValueError, InvalidCall) as exc:
            result = str(exc) if isinstance(exc, InvalidCall) else "json"
        else:
            result = "valid"
        # Record only bounded counters and internal flags, never model or ticket text.
        meta = reply if isinstance(reply, dict) else {}
        tokens = meta.get("eval_count")
        msg = meta.get("message")
        log.info("decision attempt=%d result=%s tokens=%d thinking=%d",
                 attempt+1, result, tokens if type(tokens) is int and 0 <= tokens <= 100000 else -1,
                 int(isinstance(msg, dict) and bool(msg.get("thinking"))))
        if result == "valid":
            return args
        if attempt:
            raise InvalidCall(result)
    raise InvalidCall


async def route(client: httpx.AsyncClient, settings: Settings,
                ticket: Ticket, request_id: UUID) -> tuple[SendEmailArgs, str]:
    # The retry loop has no access to SMTP. Tool execution is terminal.
    try:
        async with asyncio.timeout(settings.inference_timeout):
            args = await decide(client, settings, ticket.message)
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise InferenceTimeout from exc
    log.info("id=%s tool=send_email department=%s", request_id, args.department)
    recipient = await asyncio.to_thread(send_email, args, ticket, request_id, settings)
    return args, recipient

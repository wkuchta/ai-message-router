"""Read one Mailpit delivery for the submitting browser. No mailbox listing or stored tickets."""
import asyncio
import hmac
import re
import time
from email import policy
from email.errors import MessageError
from email.parser import BytesParser

import httpx
from fastapi import HTTPException
from pydantic import BaseModel

from .schema import Ticket

NO_STORE = {"Cache-Control": "no-store"}


class Preview(BaseModel):
    request_id: str
    recipient: str
    reply_to: str
    subject: str
    message: str


def _sign(key: bytes, *parts: str) -> str:
    # IDs, addresses and Ticket.message cannot contain a NUL.
    return hmac.digest(key, "\0".join(parts).encode(), "sha256").hex()


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def issue(key: bytes, ttl: int, request_id: str, recipient: str, ticket: Ticket) -> str:
    expiry = str(int(time.time()) + ttl)
    # Bind the original contents without embedding readable fields or an unsalted hash.
    proof = _sign(key, "mail", request_id, recipient, ticket.email, _lf(ticket.message))
    signature = _sign(key, "preview", request_id, expiry, proof)
    return f"{expiry}.{proof}.{signature}"


def _authorize(key: bytes, request_id: str, token: str) -> str:
    if re.fullmatch(r"[0-9]{1,12}\.[a-f0-9]{64}\.[a-f0-9]{64}", token):
        expiry, proof, signature = token.split(".")
        expected = _sign(key, "preview", request_id, expiry, proof)
        if hmac.compare_digest(signature, expected) and int(expiry) > time.time():
            return proof
    raise HTTPException(404, "Podgląd jest niedostępny lub wygasł.", headers=NO_STORE)


class Mismatch(Exception):
    pass


async def _source(client: httpx.AsyncClient, request_id: str) -> bytes:
    # Mailpit may still be indexing the accepted message.
    for delay in (0, 0.1, 0.3):
        await asyncio.sleep(delay)
        response = await client.get("/api/v1/search", params={
            "query": f'subject:"{request_id}"', "limit": 2})
        found = response.raise_for_status().json()
        messages = found["messages"] or []
        if not messages:
            continue
        if len(messages) != 1 or found.get("messages_count", 1) != 1:
            raise Mismatch
        mid = messages[0]["ID"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", mid):
            raise Mismatch
        result = await client.get(f"/api/v1/message/{mid}/raw")
        return result.raise_for_status().content
    raise TimeoutError


def _verified(raw: bytes, request_id: str, key: bytes, proof: str) -> Preview:
    if len(raw) > 32768:
        raise Mismatch
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    subject = f"[Router] {request_id}"
    for name, value in {"X-Request-ID": request_id, "Subject": subject,
                        "Message-ID": f"<{request_id}@router.example.com>"}.items():
        if msg.get_all(name) != [value]:
            raise Mismatch
    if ("Cc" in msg or "Bcc" in msg or msg.get_content_type() != "text/plain"
            or len(msg.get_all("Content-Type", [])) != 1 or msg.get_content_charset() != "utf-8"
            or msg.get_all("Content-Transfer-Encoding") != ["base64"]):
        raise Mismatch

    def address(name):
        headers = msg.get_all(name, [])
        if len(headers) != 1 or headers[0].defects or len(headers[0].addresses) != 1:
            raise Mismatch
        return headers[0].addresses[0].addr_spec

    if address("From") != "router@example.com":
        raise Mismatch
    recipient, reply_to = address("To"), address("Reply-To")
    body = _lf(msg.get_content(errors="strict"))
    if msg.defects:
        raise Mismatch
    # The MIME encoder adds a final newline only when the text lacks one.
    for text in (body, body.removesuffix("\n")):
        if hmac.compare_digest(proof, _sign(key, "mail", request_id, recipient, reply_to, text)):
            return Preview(request_id=request_id, recipient=recipient, reply_to=reply_to,
                           subject=subject, message=text)
    raise Mismatch


async def get_preview(client: httpx.AsyncClient, request_id: str, key: bytes, token: str) -> Preview:
    proof = _authorize(key, request_id, token)
    try:
        async with asyncio.timeout(3):
            raw = await _source(client, request_id)
        _authorize(key, request_id, token)
        return _verified(raw, request_id, key, proof)
    except (TimeoutError, httpx.HTTPError):
        raise HTTPException(503, "Nie udało się potwierdzić wiadomości w Mailpicie.",
                            headers={**NO_STORE, "Retry-After": "1"}) from None
    except (Mismatch, MessageError, ValueError, TypeError, LookupError, AttributeError):
        raise HTTPException(409, "Wiadomość nie przeszła weryfikacji.", headers=NO_STORE) from None

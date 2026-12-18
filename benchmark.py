"""Sekwencyjny test routera i wiadomości przechwyconych przez Mailpit."""

import argparse
import json
import math
import re
import statistics
import time
from email import policy
from email.parser import BytesParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

INTERNAL_HTTP = build_opener(ProxyHandler({}))
CASES = Path(__file__).parent / "evaluation" / "cases.json"
DEPARTMENTS = ("human-resources", "kadry", "help-desk", "it", "other")
API = "http://127.0.0.1:8000/api/v1/messages"
MAILPIT = "http://mailpit:8025/api/v1"


class CheckError(Exception):
    """Komunikat bez treści żądania lub odpowiedzi."""


def fetch(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {} if payload is None else {"Content-Type": "application/json"}
    req = Request(url, data=data, headers=headers)
    with INTERNAL_HTTP.open(req, timeout=5 if data is None else 150) as response:
        if response.status != 200:
            raise CheckError(f"HTTP {response.status}")
        return response.read()


def mail_source(request_id):
    # Wyszukiwanie po identyfikatorze, bez założenia, że nasz mail jest ostatni.
    params = urlencode({"query": f'subject:"{request_id}"', "limit": 2})
    for delay in (0, 0.1, 0.2, 0.4, 0.8):
        time.sleep(delay)
        found = json.loads(fetch(f"{MAILPIT}/search?{params}"))
        messages = found["messages"] or []
        if not messages:
            continue
        if len(messages) != 1 or found.get("messages_count", 1) != 1:
            raise CheckError("duplikat wiadomości")
        msg_id = quote(messages[0]["ID"], safe="")
        return fetch(f"{MAILPIT}/message/{msg_id}/raw")
    raise CheckError("brak wiadomości")


def verify_mail(source, request_id, sender, text, department):
    msg = BytesParser(policy=policy.default).parsebytes(source)
    for name, value in {
        "X-Request-ID": request_id,
        "Message-ID": f"<{request_id}@router.example.com>",
        "Subject": f"[Router] {request_id}",
    }.items():
        if msg.get_all(name) != [value]:
            raise CheckError(name)
    if "Cc" in msg or "Bcc" in msg:
        raise CheckError("dodatkowy odbiorca")
    for name, value in {"To": f"{department}@example.com", "Reply-To": sender}.items():
        addresses = [a.addr_spec for h in msg.get_all(name, []) for a in h.addresses]
        if addresses != [value]:
            raise CheckError(name)
    if msg.get_content_type() != "text/plain":
        raise CheckError("format wiadomości")
    body = msg.get_content().replace("\r\n", "\n")
    # SMTP może dopisać końcowy CRLF. Zachowujemy wszystkie pozostałe znaki.
    if body not in (text, text + "\n"):
        raise CheckError("treść wiadomości")


def run_case(case):
    sender = f"bench-{uuid4().hex}@example.com"
    row = {"id": case["id"], "expected": case["department"], "actual": None,
           "model": None, "api_ms": None, "error": None}
    stage = "API"
    try:
        start = time.perf_counter()
        raw = fetch(API, {"email": sender, "message": case["message"]})
        row["api_ms"] = round((time.perf_counter() - start) * 1000, 1)
        result = json.loads(raw)
        department = result["department"]
        request_id = result["request_id"]
        if (department not in DEPARTMENTS or result["status"] != "sent"
                or result["tool"] != "send_email"
                or result["recipient"] != f"{department}@example.com"
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", request_id)
                or not isinstance(result["model"], str) or not result["model"]):
            raise CheckError("nieprawidłowa odpowiedź")
        row.update(actual=department, model=result["model"])
        stage = "Mailpit"
        verify_mail(mail_source(request_id), request_id, sender, case["message"], department)
    except HTTPError as exc:
        row["error"] = f"{stage} HTTP {exc.code}"
    except CheckError as exc:
        row["error"] = f"{stage} / {exc}"
    except (OSError, HTTPException, KeyError, ValueError, TypeError, LookupError) as exc:
        row["error"] = f"{stage} / {type(exc).__name__}"
    return row


def summarize(rows):
    n = len(rows)
    matrix = {dept: dict.fromkeys(DEPARTMENTS, 0) for dept in DEPARTMENTS}
    times = sorted(r["api_ms"] for r in rows if r["api_ms"] is not None)
    for r in rows:
        if r["actual"]:
            matrix[r["expected"]][r["actual"]] += 1
    errors = [r for r in rows if r["error"]]
    mistakes = [r for r in rows if r["actual"] and r["expected"] != r["actual"]]
    failures = [r for r in rows if r["error"] or r["expected"] != r["actual"]]
    correct = sum(matrix[d][d] for d in DEPARTMENTS)
    return {
        "models": sorted({r["model"] for r in rows if r["model"]}),
        "cases": n, "correct_routes": correct, "accuracy_pct": round(100 * correct / n, 2),
        "misrouted": len(mistakes), "verified_mail": n - len(errors),
        "api_errors": sum(r["error"].startswith("API") for r in errors),
        "mail_errors": sum(r["error"].startswith("Mailpit") for r in errors),
        "passed": n - len(failures), "matrix": matrix, "failures": failures,
        "api_ms": {
            "first": rows[0]["api_ms"], "min": times[0] if times else None,
            "median": round(statistics.median(times), 1) if times else None,
            "p95": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        },
    }


def combine(pilot, validation):
    """Recompute all metrics from individual responses, preserving request order."""
    rows = pilot["rows"] + validation["rows"]
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if len(pilot["rows"]) != 25 or [(r["id"], r["expected"]) for r in rows] != [
            (c["id"], c["department"]) for c in cases]:
        raise ValueError("Oczekiwano dwóch kolejnych części tego samego zestawu (25 + 75).")
    if len({r["model"] for r in rows if r["model"]}) != 1:
        raise ValueError("Obie części muszą dotyczyć tego samego modelu.")
    return {**summarize(rows), "rows": rows}


def describe(report):
    print("Model", ", ".join(report["models"]) or "—")
    print("Sprawy {cases} | poprawny dział {correct_routes} ({accuracy_pct}%) | "
          "pomyłki {misrouted} | potwierdzone maile {verified_mail} | "
          "pełny sukces {passed}".format(**report))
    print("Błędy API {api_errors} | błędy Mailpit {mail_errors}".format(**report))
    print("API HTTP 200 [ms] | pierwszy {first} | min {min} | mediana {median} | "
          "p95 {p95}".format(**{k: v if v is not None else "—" for k, v in report["api_ms"].items()}))
    print("Macierz decyzji API (wiersze oczekiwane, kolumny wybrane)")
    print(f"{'':16}", *(f"{d:>15}" for d in DEPARTMENTS))
    for label, counts in report["matrix"].items():
        print(f"{label:16}", *(f"{v:15}" for v in counts.values()))
    for r in report["failures"]:
        print(r["id"], r["expected"], "→", r["actual"] or "—", r["error"] or "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="liczba pierwszych przypadków")
    parser.add_argument("--json", action="store_true", help="raport JSON")
    parser.add_argument("--offset", type=int, default=0, help="liczba pomijanych przypadków")
    parser.add_argument("--rows", action="store_true", help="zwróć czasy wszystkich spraw w JSON")
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--fresh", action="store_true", help="zestaw 20 spraw z etapu 1")
    suite.add_argument("--unseen", action="store_true", help="odrębny zestaw 20 nowych spraw")
    suite.add_argument("--validation", action="store_true", help="50 spraw z porównania GPU")
    suite.add_argument("--holdout050", action="store_true", help="nowa próba 20 spraw dla 0.5.0")
    suite.add_argument("--holdout061", action="store_true", help="50 spraw dla wersji 0.6.1")
    parser.add_argument("--stop-on-errors", type=int, default=0, help="zatrzymaj po N kolejnych błędach API")
    args = parser.parse_args()
    source = CASES.with_name("fresh.json") if args.fresh else CASES
    if args.unseen:
        source = CASES.with_name("unseen.json")
    if args.validation:
        source = CASES.with_name("validation.json")
    if args.holdout050:
        source = CASES.with_name("holdout050.json")
    if args.holdout061:
        source = CASES.with_name("holdout061.json")
    cases = json.loads(source.read_text(encoding="utf-8"))
    if args.stop_on_errors < 0:
        parser.error("liczba błędów nie może być ujemna")
    if args.rows and not args.json:
        parser.error("--rows wymaga --json")
    if not 0 <= args.offset < len(cases):
        parser.error("nieprawidłowy początek zakresu")
    cases = cases[args.offset:]
    if args.limit is not None and not 1 <= args.limit <= len(cases):
        parser.error(f"--limit musi być w zakresie 1–{len(cases)}")
    rows = []
    consecutive = 0
    for case in cases[:args.limit]:
        begin = time.perf_counter()
        row = run_case(case)
        row["elapsed_ms"] = round((time.perf_counter()-begin)*1000, 1)
        rows.append(row)
        consecutive = consecutive + 1 if (row["error"] or "").startswith("API") else 0
        if args.stop_on_errors and consecutive >= args.stop_on_errors:
            break
    report = summarize(rows)
    if args.rows:
        report["rows"] = rows
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        describe(report)
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())

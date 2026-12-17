"""Generate demo credentials or test this host's loopback-only gateway."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import time

API = "/api/v1/messages"


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def initialize(folder):
    require(os.getuid() != 0, "Uruchom jako użytkownik bez uprawnień root.")
    require(folder.is_absolute() and Path(__file__).resolve().parents[2] not in folder.resolve().parents,
            "Wybierz bezwzględną ścieżkę poza projektem.")
    password = secrets.token_urlsafe(24)
    digest = subprocess.run(["openssl", "passwd", "-6", "-stdin"],
                            input=password + "\n", text=True, capture_output=True, check=True).stdout.strip()
    require(digest.startswith("$6$"), "Potrzebny jest OpenSSL z obsługą SHA-512 crypt.")
    os.umask(0o077)
    folder.mkdir(mode=0o700, exist_ok=False)
    (folder / "htpasswd").write_text("demo:" + digest + "\n", encoding="ascii")
    (folder / "password").write_text(password + "\n", encoding="ascii")
    print("Utworzono dane dla użytkownika demo. Hasło jest w prywatnym pliku password.")


def check(folder, send=False, rate=False):
    require(folder.stat().st_mode & 0o077 == 0, "Katalog wymaga uprawnień 0700.")
    token = "demo:" + (folder / "password").read_text(encoding="ascii").strip()
    auth = "Basic " + base64.b64encode(token.encode()).decode()
    port = int(os.environ.get("DEMO_PORT", "18743"))

    def call(path, status, *, data=None, login=True, extra=None):
        headers = {"Authorization": auth} if login else {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        headers.update(extra or {})
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=115 if send else 10)
        try:
            conn.request("GET" if data is None else "POST", path, data, headers)
            response = conn.getresponse()
            body = response.read()
            require(response.status in (status if isinstance(status, tuple) else (status,)),
                    f"Brama HTTP {response.status}, oczekiwano {status}.")
            return response, body
        finally:
            conn.close()

    for _ in range(30):
        try:
            challenge, _ = call("/", 401, login=False)
            break
        except (OSError, http.client.HTTPException):
            time.sleep(1)
    else:
        raise SystemExit("Brama nie odpowiada.")
    require(challenge.getheader("WWW-Authenticate", "").startswith("Basic "), "Brak wyzwania Basic.")
    call("/ready", 401, login=False)
    call("/static/router.js", 401, login=False)
    call(API, 401, data=b"{}", login=False)
    for path in ("/api/v1/docs", "/api/v1/openapi.json", "/api/v1/messages/abc/preview",
                 "/api/v1/info", "/api/tags", "/mailpit/", "/health"):
        call(path, 404)
    call(API, 405)
    call("/ready?test=1", 400)
    call(API, 413, data=b"x" * 16385)
    call(API, 415, data=b"{}", extra={"Content-Type": "text/plain"})
    call(API, 403, data=b"{}", extra={"Sec-Fetch-Site": "cross-site"})
    response, page = call("/", 200)
    require(b"router.js" in page and response.getheader("Cache-Control") == "no-store"
            and response.getheader("Content-Security-Policy"), "Panel lub nagłówki.")
    for path in ("router.js", "router.css", "metrics.json", "fonts/400Regular.woff", "fonts/700Bold.woff"):
        require(call("/static/" + path, 200)[1], "Pusty zasób.")
    require(json.loads(call("/ready", 200)[1])["status"] == "ready", "Model nie jest gotowy.")
    print("PASS login, assets, ready, blocked routes, body limit, cross-site, content type")
    if send:
        ticket = {"email": "demo@example.com", "message": "Nie działa mi komputer."}
        response, body = call(API, 200, data=json.dumps(ticket).encode(), extra={"X-Demo-Preview": "1"})
        receipt = json.loads(body)
        key = response.getheader("X-Preview-Token")
        require(key and receipt["status"] == "sent", "Brak potwierdzenia lub klucza.")
        url = API + "/" + receipt["request_id"] + "/preview"
        call(url, 401, login=False)
        call(url, 404)
        mail = json.loads(call(url, 200, extra={"X-Preview-Token": key})[1])
        require(mail["request_id"] == receipt["request_id"] and mail["reply_to"] == ticket["email"]
                and mail["message"] == ticket["message"] and mail["recipient"] == receipt["recipient"]
                and receipt["department"] == "help-desk", "Niezgodność testowej wiadomości.")
        print("PASS POST, protected preview, verified mail")
    if rate:
        statuses = [call(API, (422, 429), data=b"{}")[0].status for _ in range(5)]
        require(429 in statuses, "Brak ograniczenia żądań.")
        print("PASS HTTP 429")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("init", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("folder", type=Path)
    cmd.add_argument("--send", action="store_true", help="Wyślij jedno zgłoszenie testowe.")
    cmd.add_argument("--rate", action="store_true", help="Sprawdź ograniczenie POST po serii pustych zgłoszeń.")
    opts = parser.parse_args()
    if opts.action == "init":
        initialize(opts.folder)
    else:
        check(opts.folder, opts.send, opts.rate)

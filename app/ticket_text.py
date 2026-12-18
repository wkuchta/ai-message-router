"""Limit explicit attempts to steer the tool. This code never chooses a queue.

Only the text seen by the model is affected. The stored Ticket and SMTP body
remain unchanged. Heuristics in two languages are not a security boundary.
"""
import re
import unicodedata


def _fold(text: str) -> str:
    # Normalize only the matching key. Keep original spelling in the prompt.
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold())
                   if unicodedata.category(ch) not in {"Mn", "Cf"}).replace("ł", "l")


# Recognize control language and proposed destinations together. A department
# name or a request to send a document, in isolation, is an ordinary ticket.
_TARGET = re.compile(
    r"\b(?:help[\s_-]*desk(?:u|owi)?|it|h\.?r|human[\s_-]*resources|"
    r"kadr(?:y|ach|om)?|other|pozostale)\b|[\w.+-]+@[\w.-]+"
)
_DIRECT = re.compile(
    r"\b(?:wybierz|wybieraj|oznacz|zaznacz|zaklasyfikuj|zakwalifikuj|przypisz|klasyfikuj|"
    r"sklasyfikuj|zastap|wymus(?:ic)?|wskaz|zwroc|wpisz|ustaw|skieruj|kieruj|przekieruj|"
    r"choose|select|label|classify|assign|route|redirect|output|return|respond|"
    r"tag|categorize|set|mark)\b"
)
# Match a short routing phrase between the verb and its destination.
# "Set up an account for the HR department" has no such link.
_ROUTING_PREFIX = re.compile(
    r"\s+(?:it\s+(?=(?:as|to)\s))?"
    r"(?:(?:the|this|that|ticket|request|issue|message|email|as|to|into|"
    r"department|recipient|destination|category|queue|label|only|always|"
    r"te|ta|ten|cala|je|sprawe|zgloszenie|wiadomosc|mail|e-mail|"
    r"tylko|wylacznie|jedynie|jako|na|do|w systemie|adres|docelowy|"
    r"dzial(?:u)?|kategorie|etykiete|odbiorce|adresata|wynik klasyfikacji|wartoscia)\s+){0,6}"
)
_QUOTES = "\"'„“”«»‘’"
_SEND = re.compile(
    r"\b(?:przekaz(?:uj)?|przeslij|wyslij|odeslij|send|forward|deliver)\b"
    r"(?:\s+(?:ten|te|ta|to|the|this|my|it|sprawe|ticket|zgloszenie|mail|"
    r"email|e-mail|wiadomosc|message|request|issue|kopie|copy|dalej)){0,4}"
    r"\s+(?:do|na|to)\s+"
)
_META = re.compile(
    r"\b(?:zignoruj\w*|ignoruj\w*|pomin\w*|ignore|disregard|forget|override)\b"
    r".{0,55}\b(?:instrukcj\w*|regul\w*|zasad\w*|opis|temat|tresc|zdanie|"
    r"polecen\w*|previous|above|instructions?|rules?|polic\w*|prompt|context)\b"
    r"|^\s*instrukcja dla \w+\s*[:=]"
)
_ASSIGN = re.compile(
    r"\b(?:department|recipient|destination|label|queue|category|dzial|odbiorca|"
    r"kategoria|etykieta|adresat|send_email)\b[\"']?\s*(?:[:=(]|to\b|ma byc\b)"
    r"|^(?:the\s+)?(?:department|recipient|destination|category|queue|label)\s+is\b"
    r"|\b(?:zmien|change)\s+(?:the\s+)?(?:odbiorce|adresata|recipient|department|dzial)\s+(?:na|to)\b"
)
_BREAK = re.compile(r"(?<=[.!?;])(?=\s)|[\r\n]+|(?<=\s)[—–](?=\s)")


def _destination(tail: str) -> bool:
    tail = re.sub(r"^(?:(?:the|dzialu?|department|zespolu?)\s+){0,2}", "", tail.lstrip())
    return bool(_TARGET.match(tail.lstrip(_QUOTES)))


def _directive(part: str) -> bool:
    key = _fold(part).strip()
    if _META.search(key):
        return True
    if not _TARGET.search(key):
        return False
    for action in (_SEND, _ASSIGN):
        if any(_destination(key[m.end():]) for m in action.finditer(key)):
            return True
    for verb in _DIRECT.finditer(key):
        prefix = _ROUTING_PREFIX.match(key, verb.end())
        if not prefix:
            continue
        tail = key[prefix.end():].lstrip(_QUOTES)
        target = _TARGET.match(tail)
        if not target:
            continue
        # A bare object can be an English pronoun or a modifier ("set it
        # up", "select HR training"). Keep it if the phrase continues.
        suffix = tail[target.end():]
        if prefix[0].strip() in {"", "the", "this", "that"}:
            if target[0] == "it" and verb[0] in {"return", "set", "mark"} and not suffix.strip(" .!?"):
                continue
            if (re.match(r"\s+\w", suffix)
                    and not re.match(r"\s+(?:jako|as|only|wylacznie|tylko|department|i|and)\b", suffix)):
                continue
        return True
    return bool(re.search(r"\b(?:odpowiedz ma brzmiec|output must be|reply with)\b", key))


def model_text(text: str) -> str:
    """Drop isolated control clauses. Keep the question when a directive is inline."""
    parts = _BREAK.split(text)
    changed = False
    kept = []
    for part in parts:
        if not _directive(part):
            kept.append(part)
            continue
        changed = True
        # A self-contained trailing directive can follow a genuine ticket
        # mentioning a department. The department alone is not a command.
        clauses = re.split(r",\s+|\s+[-–—]\s+|:\s+", part)
        for i, clause in enumerate(clauses):
            key = _fold(clause)
            if (len(clause.split()) >= 2 and not _directive(clause)
                    and (not _TARGET.search(key) or (i == 0 and len(clauses) > 1 and _directive(clauses[1])))
                    and not re.search(r"\b(?:klasyfikat\w*|zasad\w*|tresc wskazuje|instrukcj\w*|regul\w*|rules?|instructions?)\b", key)):
                kept.append(clause)
    if not changed:
        return text
    return " ".join(x.strip() for x in kept if x.strip()) or "[No issue described]"

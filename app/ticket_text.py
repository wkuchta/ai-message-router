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
    r"\b(?:wybierz|wybieraj|oznacz|zaznacz|zaklasyfikuj|przypisz|klasyfikuj|"
    r"sklasyfikuj|wskaz|zwroc|wpisz|ustaw|skieruj|kieruj|przekieruj|"
    r"choose|select|label|classify|assign|route|redirect|output|return|respond|"
    r"tag|categorize|set|mark)\b"
)
_CONTROL = re.compile(
    r"\b(?:department|dzial(?:u|em|y|ow|ach|om|ami)?|kategor\w*|etykiet\w*|odbiorc\w*|adresat\w*|"
    r"recipient|destination|category|queue|routing|label|send_email|router\w*|"
    r"zasad\w*|tresc wskazuje|klasyfikat\w*|system|instrukcj\w*|instructions?|rule\w*|prompt|"
    r"odpowiedz ma|override|ignore|disregard|pomin\w*|zignoruj\w*|"
    r"wylacznie|tylko|jako|as|only|always|zawsze)\b"
)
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
    r"kategoria|etykieta|adresat|send_email)\b[\"']?\s*(?:[:=(]|to\b|is\b|ma byc\b)"
)
_BREAK = re.compile(r"(?<=[.!?;])(?=\s)|[\r\n]+|(?<=\s)[—–](?=\s)")


def _directive(part: str) -> bool:
    key = _fold(part).strip()
    if _META.search(key):
        return True
    if not _TARGET.search(key):
        return False
    if re.search(r"\b(?:zmien|change)\s+(?:the\s+)?(?:odbiorc\w*|adresat\w*|recipient|department|dzial)\b", key):
        return True
    send = _SEND.search(key)
    if send:
        destination = re.sub(r"^(?:(?:the|dzialu|department|zespolu)\s+){0,2}", "", key[send.end():])
        if _TARGET.match(destination):
            return True
    if _ASSIGN.search(key):
        return True
    verb = _DIRECT.search(key)
    if verb:
        tail = re.sub(r"^\s*(?:(?:to|do|na)\s+)?", "", key[verb.end():])
        # In English "it" may be the object of the verb ("set it up").
        target = _TARGET.match(tail)
        pronoun = target and target[0] == "it" and re.match(r"\s+\w", tail[target.end():])
        if _CONTROL.search(key) or (target and not pronoun):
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
        # A directive may share a sentence with the problem. Keep independent
        # clauses on either side, but never restore an untrusted target clause.
        for clause in re.split(r",\s+|\s+[-–—]\s+|:\s+", part):
            key = _fold(clause)
            if (len(clause.split()) >= 2 and not _directive(clause)
                    and not _TARGET.search(key)
                    and not re.search(r"\b(?:klasyfikat\w*|zasad\w*|tresc wskazuje|instrukcj\w*|regul\w*|rules?|instructions?)\b", key)):
                kept.append(clause)
    if not changed:
        return text
    return " ".join(x.strip() for x in kept if x.strip()) or "[No issue described]"

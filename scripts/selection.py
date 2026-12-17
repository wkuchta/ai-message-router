"""Ranking by complete, verified deliveries, then availability and speed."""
import json
import sys
from pathlib import Path

PROFILES = {"BASE":"en-v2", "QUOTED":"quoted", "DISPATCH":"dispatch"}


def read(folder, phase):
    source = folder / (phase + ".metrics")
    if not source.is_file():
        return None
    label, raw = source.read_text().split("=", 1)
    data = json.loads(raw)
    if label != "MEASURE_" + phase or data["phase"] != phase:
        raise ValueError("Phase mismatch")
    return data


def choose(records):
    ranking = {}
    for key in PROFILES:
        r = records.get(key)
        if not r or len(r["rows"]) != 20 or r["passed"] < 1:
            continue
        if not r["stable"] or any((row[4] or "").startswith("Mailpit") for row in r["rows"]):
            continue
        ranking[key] = (r["passed"], r["verified"], -r["median"])
    if not ranking:
        raise ValueError("No complete pilot with successful delivery")
    return max(ranking, key=ranking.get)


def verify(records, winner):
    if choose(records) != winner:
        raise ValueError("Mismatched selection")
    expected = dict(PROFILES, CHECK=PROFILES[winner], HOLD=PROFILES[winner])
    if winner != "BASE":
        expected["CONTROL"] = "en-v2"
    for phase, profile in expected.items():
        item = records.get(phase)
        n = 15 if phase == "CHECK" else 20
        if not item or item["planned"] != n or len(item["rows"]) != n:
            raise ValueError("Incomplete trial: " + phase)
        if (item["model"] != "qwen3:1.7b" or item["profile"] != profile or
                item["id"] != records[winner]["id"] or not item["stable"]):
            raise ValueError("Check model and state: " + phase)
    for a,b in [("BASE","QUOTED"),("BASE","DISPATCH"),("HOLD","CONTROL")]:
        if records.get(b) and [x[0] for x in records[a]["rows"]] != [x[0] for x in records[b]["rows"]]:
            raise ValueError("Unpaired cases")


if __name__ == "__main__":
    path, task = Path(sys.argv[1]), sys.argv[2]
    items = {key:read(path,key) for key in (*PROFILES,"CHECK","HOLD","CONTROL")}
    if task == "select":
        print(choose(items))
    elif task == "verify":
        verify(items, (path / "winner").read_text().split()[1])
    else:
        raise SystemExit(2)

"""Summarize non-sensitive counters from one trial. Never echo user or model text."""
import json
import re
import sys
from collections import Counter
from pathlib import Path


def select(folder):
    choices = {}
    for key in ("REF", "MINI", "ALT", "INST"):
        path = folder / (key + ".json")
        if not path.is_file():
            continue
        r = json.loads(path.read_text())
        if r["cases"] == 15 and not r["mail_errors"] and r["passed"]:
            choices[key] = (r["passed"], r["verified_mail"], -r["api_ms"]["median"])
    if not choices:
        raise SystemExit("No complete pilot with successful delivery")
    return max(choices, key=choices.get)


def verify(folder):
    """Distinguish a completed experiment from a partial report after early stops."""
    winner = select(folder)
    needed = {"REF": 15, "MINI": 15, "ALT": 15, "INST": 15, "CTRL": 1, "FRESH": 20}
    if winner != "REF":
        needed["BASE"] = 20
    results = {}
    for phase, count in needed.items():
        path = folder / (phase + ".metrics")
        if not path.is_file():
            raise SystemExit("Missing measurement: " + phase)
        key, value = path.read_text().split("=", 1)
        result = json.loads(value)
        if (key != "MEASURE_" + phase or result["phase"] != phase
                or len(result["rows"]) != count or result["planned"] != count):
            raise SystemExit("Incomplete trial: " + phase)
        results[phase] = result
    for check, pilot in (("FRESH", winner), ("BASE", "REF")):
        if check in results and any(results[check][k] != results[pilot][k]
                                    for k in ("model", "id", "profile")):
            raise SystemExit("Changed configuration: " + check)


def gib(value):
    for suffix, divisor in [("GiB", 1), ("MiB", 1024), ("KiB", 1024**2), ("B", 1024**3)]:
        if value.endswith(suffix):
            return float(value[:-len(suffix)]) / divisor
    raise ValueError(value)


def extract(folder, key, expected):
    def read(ext):
        return (folder / (key + "." + ext)).read_text()

    data = json.loads(read("json"))
    rows = data["rows"]
    if len(rows) != expected and not (
            len(rows) >= 3 and all((r["error"] or "").startswith("API") for r in rows[-3:])):
        raise SystemExit("Incomplete trial")
    lines = read("env").splitlines()
    phase, model, profile, cpu, memory, swap = lines[0].split()
    if phase != key or cpu != "2000000000" or memory != swap:
        raise SystemExit("Unexpected limits")
    model_id = next(line.split()[1] for line in lines[1:] if line.startswith(model + " "))
    counters = re.findall(r"decision attempt=(\d+) result=(\w+) tokens=(-?\d+) thinking=(\d+)", read("api.log"))
    samples = [s.split() for s in read("stats").splitlines() if len(s.split()) >= 4]
    return {
        "phase":key, "model":model, "id":model_id, "profile":profile,
        "planned":expected, "cpu":int(cpu)//10**9, "ram":int(memory)//2**30,
        "peak_gib":round(max((gib(s[3]) for s in samples),default=0),4),
        "min_available_gib":round(min(int(s.split()[1]) for s in read("host.tsv").splitlines())/2**20,4),
        "peak_cpu":max((float(s[2].rstrip("%")) for s in samples),default=0),
        "stable":"OOMKilled=false restart_count=0" in lines,
        "attempts":dict(Counter(s[1] for s in counters)), "second":sum(s[0]=="2" for s in counters),
        "thinking_present":sum(s[3]=="1" for s in counters),
        "max_tokens":max((int(s[2]) for s in counters),default=None),
        "rows":[[r["id"], r["actual"], r["api_ms"], r["elapsed_ms"], r["error"]] for r in rows],
        "passed":data["passed"], "verified":data["verified_mail"], "median":data["api_ms"]["median"]
    }


if __name__ == "__main__":
    path, phase = Path(sys.argv[1]), sys.argv[2]
    if phase == "select":
        print(select(path))
    elif phase == "verify":
        verify(path)
    else:
        print("MEASURE_" + phase + "=" + json.dumps(extract(path,phase,int(sys.argv[3])), separators=(",",":")))

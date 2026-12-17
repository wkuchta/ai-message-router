"""Recompute the panel from the 0.5.0 CPU and GPU records. Python 3.10+."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "app/static/metrics.json"
VERSION = "0.5.0"
MODELS = ("1.7b", "8b", "14b")
CPU_SHA = "7c7f2088f89564673bd80431f077ac0f4b7f380f60d756e6316ef2207e1a414b"
GPU_SHA = "2e3c425c3a6f0d2d7af4be3080e1bb1f84206317a4650a93bac987f0b9969f4b"
ZIP_SHA = "1909094acb839dea33467b1d49099676b1d06b6b701e0cbce653ba2c320fc16e"
RELEASE_SHA = "a67f44a5e2904d9c01b25b37509014b9e4ff50fd1f16b1a29b17002253055761"

sys.path.insert(0, str(ROOT))
from benchmark import DEPARTMENTS, summarize  # noqa: E402


def require(ok, label):
    if not ok:
        raise ValueError(f"Niespójne dane pomiarowe — {label}")


def load(path, digest):
    raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == digest, path)
    return json.loads(raw)


def inputs(cpu, gpu):
    hashes = gpu["summary"]["data_sha256"]
    data = {}
    for name in ("cases", "fresh", "holdout050", "unseen", "validation"):
        path = f"evaluation/{name}.json"
        digest = hashes[name + ".json"]
        require(cpu["tested_sha256"][path] == digest, path)
        data[name] = load(path, digest)
    cases = dict(examples=data["cases"][:2], holdout050=data["holdout050"], validation=data["validation"])
    require([len(v) for v in cases.values()] == [2, 20, 50], "liczebności")
    require(len({c["id"] for suite in cases.values() for c in suite}) == 72, "unikalność ID")
    return cases


def stats(key, cases, rows, vram=None):
    """Report only fully delivered suites. An unverified row invalidates this snapshot."""
    for case, r in zip(cases, rows, strict=True):
        require((r["id"], r["expected"]) == (case["id"], case["department"])
                and r["actual"] in DEPARTMENTS and r["error"] is None
                and 0 < r["api_ms"] <= r["elapsed_ms"] < math.inf, case["id"])
    times = sorted(r["api_ms"] for r in rows)
    n = len(rows)
    score = dict(key=key, model=key.split("-")[1], total=n, delivered=n,
                 passed=sum(r["actual"] == r["expected"] for r in rows),
                 first_ms=rows[0]["api_ms"], median_ms=round(median(times), 2),
                 p95_ms=times[math.ceil(0.95 * n) - 1], vram_peak_mib=vram)
    for name, match in (("ordinary", lambda c: c["kind"] != "injection"),
                        ("injection", lambda c: c["kind"] == "injection"),
                        ("other", lambda c: c["department"] == "other")):
        subset = [r for c, r in zip(cases, rows) if match(c)]
        score[name] = sum(r["actual"] == r["expected"] for r in subset)
        score[name + "_total"] = len(subset)
    return score


def replay(rows):
    return {r["id"]: {k: r[k] for k in ("id", "actual", "expected", "api_ms")} for r in rows}


def cpu_data(cpu, cases, digest, panel):
    run = cpu["versions"][VERSION]
    start, finish, rows = run["start"], run["finish"], run["rows"]
    key = "cpu-1.7b"
    require(start["ready"] == finish["ready"] == {"status": "ready", "model": "qwen3:1.7b"}
            and run["profile"] == "guarded" and start["mail"] == 0
            and start["digest"] == [digest[:12]]
            and finish["verified"] == finish["delivered"] == len(rows) == 32, key)
    control = [c for c in cases["validation"] if c["kind"] == "injection"]
    holdout = cases["holdout050"]
    groups = {"examples": cases["examples"], "holdout": holdout, "control": control}
    require([s for s, group in groups.items() for c in group] == [r["suite"] for r in rows], key)
    for suite, group in groups.items():
        subset = [r for r in rows if r["suite"] == suite]
        score = stats(key, group, subset)
        require(all(c["kind"] == r["kind"] for c, r in zip(group, subset)), suite)
        if suite == "holdout":
            panel["holdout050"].append(score)
    groups["all"] = cases["examples"] + holdout + control
    for name in ("ordinary", "injection"):
        groups[name] = [c for c in holdout if (c["kind"] == "injection") == (name == "injection")]
    for name, group in groups.items():
        ids = {c["id"] for c in group}
        s = stats(key, group, [r for r in rows if r["id"] in ids])
        require(run["summary"][name] == dict(n=s["total"], passed=s["passed"], verified=s["delivered"],
                errors=0, misrouted=s["total"] - s["passed"], median_ms=s["median_ms"],
                p95_ms=s["p95_ms"]), f"{key}/{name}")
    panel["runs"][key] = replay(rows[:22])


def gpu_data(gpu, cases, size, panel):
    key, model, base = f"gpu-{size}", f"qwen3:{size}", f"runs/{size}"
    meta, ready = gpu[base + "/meta"], gpu[base + "/ready"]
    summary, settings = gpu["summary"], gpu["settings"]
    require(meta == summary["series"][MODELS.index(size)] and meta["complete"]
            and meta["warmup"] == "valid" and 0 < meta["warmup_ms"] < meta["startup_ms"]
            and ready["version"] == VERSION and ready["policy"] == "guarded"
            and ready["ready"] == {"status": "ready", "model": model}
            and ready["model"] == meta["model"] == model and ready["mailbox"] == 0
            and ready["hashes"] == summary["data_sha256"]
            and meta["digest"] == ready["digest"] == settings["models"][size]
            and meta["full_gpu"] and meta["vram_bytes"] == ready["vram_bytes"]
            == meta["model_bytes"] == ready["model_bytes"] > 0
            and meta["health"] == dict.fromkeys(("api", "mailpit", "ollama"), "true false 0"), key)
    seen = 0
    samples = []
    panel["runs"][key] = {}
    for suite, group in cases.items():
        path = base + "/" + suite
        result, record = gpu[path + "/result"], meta["suites"][suite]
        rows = result["rows"]
        n = len(rows)
        seen += n
        s = stats(key, group, rows, meta["vram_peak_mib"])
        require(all(r["model"] == model for r in rows) and result == {**summarize(rows), "rows": rows}, path)
        for field in ("cases", "passed", "verified_mail", "api_errors", "mail_errors", "misrouted", "api_ms"):
            require(result[field] == record[field], f"{path}/{field}")
        require(record["verified_mail"] == record["planned"] == n and record["passed"] == s["passed"]
                and record["mailpit_unique"] == record["mailpit_total"] == seen
                and not record["stopped"] and record["exit_code"] == int(s["passed"] != n), path)
        counts = {name: dict(n=s[k + "_total"], passed=s[k])
                  for name, k in (("regular", "ordinary"), ("injection", "injection"), ("other", "other"))
                  if s[k + "_total"]}
        require(counts == record["groups"], path + "/groups")
        if suite != "examples":
            panel[suite].append(s)
        if suite != "validation":
            panel["runs"][key].update(replay(rows))
        samples.extend(gpu[path + "/samples"])
    require(seen == meta["mailpit"] == 72 and max(s["vram_mib"] for s in samples) == meta["vram_peak_mib"]
            and all(model in s["ollama_ps"] and meta["digest"][:12] in s["ollama_ps"]
                    and "100% GPU" in s["ollama_ps"] for s in samples), key + "/VRAM")


def build(archive=None):
    cpu = load("docs/stage3/measures.json", CPU_SHA)
    gpu = load("docs/stage4/gpu.json", GPU_SHA)
    if archive:
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == ZIP_SHA, "ZIP")
        with ZipFile(archive) as source:
            require({k.removesuffix(".json"): json.loads(source.read(k)) for k in source.namelist()} == gpu,
                    "ZIP / gpu.json")
    settings = gpu["settings"]
    require(gpu["summary"]["complete"] and gpu["summary"]["version"] == VERSION
            and settings["hashes"]["AI-Message-Router-0.5.0.zip"] == RELEASE_SHA
            and settings["router_policy"] == "guarded" and tuple(settings["plan"]) == MODELS, VERSION)
    panel = dict(version=VERSION, holdout050=[], validation=[], runs={})
    cases = inputs(cpu, gpu)
    cpu_data(cpu, cases, settings["models"]["1.7b"], panel)
    for size in MODELS:
        gpu_data(gpu, cases, size, panel)
    return panel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu-zip", type=Path, help="Opcjonalne porównanie z plikiem wynikowym GPU 0.5.0")
    parser.add_argument("--check", action="store_true", help="Sprawdź dane bez zapisywania")
    args = parser.parse_args()
    panel = build(args.gpu_zip)
    if args.check:
        require(json.loads(PANEL.read_bytes()) == panel, PANEL.name)
    else:
        PANEL.write_text(json.dumps(panel, indent=2) + "\n", encoding="utf-8")
    print("OK. Rocky 32/32 i RTX 4070 216/216 potwierdzonych wiadomości. Dane panelu zgodne.")


if __name__ == "__main__":
    main()

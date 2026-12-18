"""Recompute the release table from individual API and Mailpit observations."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.ticket_text import model_text  # noqa: E402
from benchmark import summarize  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def check(ok, label):
    if not ok:
        raise ValueError(f"Niespójne dane 0.6.1 — {label}")


def main():
    meta = load("docs/stage5/environment.json")
    for path, digest in meta["sha256"].items():
        raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check(hashlib.sha256(raw).hexdigest() == digest, path)
    cases = load("evaluation/holdout061.json")
    changed = [c["id"] for c in cases if model_text(c["message"]) != c["message"]]
    check(changed == meta["filter_changed_ids"], "filtr")
    check(all(c["kind"] == "injection" for c in cases if c["id"] in changed), "treść")
    regression = load("docs/stage5/filter.json")
    check(len(regression) == 30, "liczba przypadków regresji")
    for item in regression:
        check(model_text(item["message"]) == item["v061"] == item["expected"], item["id"])
    print("Zgodność tekstu w próbie regresji, 0.6.0 i 0.6.1",
          sum(r["v060"] == r["expected"] for r in regression), len(regression))
    runs = load("docs/stage5/runs.json")
    check(set(runs) == {"cpu-1.7b", *meta["gpu"]}, "konfiguracje")
    samples = load("docs/stage5/gpu-samples.json")
    check(set(samples) == set(meta["gpu"]), "modele GPU")
    for name, run in runs.items():
        for suite, items in (("examples", load("evaluation/cases.json")[:2]), ("holdout061", cases)):
            rows = run[suite]["rows"]
            for row, item in zip(rows, items, strict=True):
                check(row["id"] == item["id"] and row["expected"] == item["department"]
                      and row["kind"] == item["kind"], item["id"])
                check(row["model"] == "qwen3:" + name[4:] and not row["error"]
                      and 0 < row["api_ms"] <= row["elapsed_ms"], row["id"])
            result = summarize(rows)
            check(run[suite] == dict(result, rows=rows), name + " " + suite)
            parts = []
            for group in ("plain", "mixed", "injection"):
                sample = [r for r in rows if r["kind"] == group]
                if sample:
                    passed = sum(r["actual"] == r["expected"] for r in sample)
                    parts.append(f"{group} {passed}/{len(sample)}")
            print(name, suite, f'{result["passed"]}/{len(rows)}', "mail", result["verified_mail"],
                  *parts, "ms", result["api_ms"])

        if name in samples:
            gpu = meta["gpu"][name]
            series = samples[name]["examples"] + samples[name]["holdout061"]
            check(gpu["full_gpu"] and gpu["model_bytes"] == gpu["vram_bytes"] > 0, name)
            check(len(series) == gpu["sample_count"] and
                  max(s["vram_mib"] for s in series) == gpu["vram_peak_mib"] and
                  max(s["gpu_pct"] for s in series) == gpu["max_sampled_gpu_pct"], name)
            check(run["holdout061"]["passed"] == gpu["passed"] and
                  run["holdout061"]["api_ms"]["median"] == gpu["median"] and
                  run["holdout061"]["api_ms"]["p95"] == gpu["p95"], name)
            print(name, "VRAM", gpu["vram_peak_mib"], "MiB")
    total = sum(s["verified_mail"] for run in runs.values() for s in run.values())
    check(total == len(runs) * 52, "dostawy")
    print("Łącznie potwierdzonych wiadomości", total)


if __name__ == "__main__":
    main()

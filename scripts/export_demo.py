"""Generate network-free playback of measured examples for the demo UI."""
from pathlib import Path
import base64
import html
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"


def export(target):
    metrics = json.loads((STATIC/"metrics.json").read_bytes())
    cases = {c["id"]:c for path in ("cases","holdout050")
             for c in json.loads((ROOT/"evaluation"/(path+".json")).read_bytes())}
    css = (STATIC/"router.css").read_text(encoding="utf-8")
    page = (STATIC/"index.html").read_text(encoding="utf-8")
    script = (STATIC/"router.js").read_text(encoding="utf-8")
    for font in (STATIC/"fonts").glob("*.woff"):
        css = css.replace("fonts/"+font.name, "data:font/woff;base64,"+base64.b64encode(font.read_bytes()).decode())
    presets = json.loads(re.search(r"const presets = (\[.*?\n  \]);",script,re.S)[1])
    keys = {v[0] for v in presets}
    if len(keys) != 22 or len(presets) != 22 or len(metrics["runs"]) != 4:
        raise ValueError("Niepełny zestaw")
    for profile, runs in metrics["runs"].items():
        if set(runs) != keys:
            raise ValueError(f"Niezgodność danych konfiguracji {profile}")
        for key, _, _, text in presets:
            row = runs[key]
            if (text != cases[key]["message"] or key != row["id"]
                    or row["expected"] != cases[key]["department"]
                    or not row["actual"] or row["api_ms"] <= 0):
                raise ValueError(f"Niezgodność z pomiarem {key}")
    data = {"metrics":metrics}
    js = json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    # Use the same UI with stored inputs and measured outcomes only.
    page = page.replace('<link rel="stylesheet" href="/static/router.css">','<style>'+css+'</style>')
    page = page.replace('<script defer src="/static/router.js"></script>',"""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'">""")
    page = page.replace('href="/api/v1/docs"','hidden href="#router"')
    page = page.replace('<title>','<title>Podgląd offline · ')
    page = page.replace('</body>', '<script>window.routerReplay='+js+';\n'+script+'</script>\n</body>')
    license_text=(STATIC/"fonts/OFL.txt").read_text(encoding="utf-8")
    page = page.replace("</main>","</main>\n<pre hidden>"+html.escape(license_text)+"</pre>")
    target.write_text(page,encoding="utf-8")
    print(target.name, len(keys), "zgłoszenia ×", len(metrics["runs"]), "konfiguracje")


if __name__ == "__main__":
    export(Path(sys.argv[1]) if len(sys.argv)>1 else Path("AI-Message-Router-Demo-0.6.1.html"))

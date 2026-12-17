"""Public dashboard assets must match the measured examples and API version."""
import json
from pathlib import Path
import re
import unittest

from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app()))

    def test_dashboard_and_docs(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        schema = self.client.get("/api/v1/openapi.json").json()
        self.assertIn("v" + schema["info"]["version"] + "<", page.text)
        self.assertIn("post", schema["paths"]["/api/v1/messages"])
        self.assertEqual(self.client.get("/api/v1/docs").status_code, 200)
        self.assertIn("no-store", page.headers["cache-control"])
        self.assertNotRegex(page.text, r'(?:src|href)="https?://')
        for path in ("router.js", "router.css", "metrics.json", "fonts/400Regular.woff", "fonts/700Bold.woff"):
            response = self.client.get("/static/" + path)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content)

    def test_preset_text_and_results(self):
        data = self.client.get("/static/metrics.json").json()
        script = self.client.get("/static/router.js").text
        presets = json.loads(re.search(r"const presets = (\[.*?\n  \]);", script, re.S)[1])
        cases = []
        for source, count in (("cases", 2), ("holdout050", 20)):
            cases.extend(json.loads((ROOT / "evaluation" / (source + ".json")).read_bytes())[:count])
        expected = {c["id"]: c for c in cases}
        self.assertEqual(len(presets), len(cases))
        self.assertEqual({p[0] for p in presets}, set(expected))
        self.assertEqual(set(data["runs"]), {r["key"] for r in data["holdout050"]})
        for config, runs in data["runs"].items():
            self.assertEqual(set(runs), set(expected))
            for key, _, _, text in presets:
                with self.subTest(configuration=config, case=key):
                    self.assertEqual(text, expected[key]["message"])
                    self.assertEqual(runs[key]["expected"], expected[key]["department"])
                    self.assertGreater(runs[key]["api_ms"], 0)

    def test_scores_exclude_initial_examples(self):
        data = self.client.get("/static/metrics.json").json()
        for summary in data["holdout050"]:
            runs = data["runs"][summary["key"]]
            rows = [r for key, r in runs.items() if key.startswith("h")]
            self.assertEqual(summary["total"], len(rows))
            self.assertEqual(summary["passed"], sum(r["actual"] == r["expected"] for r in rows))

from base64 import b64encode
from http.client import HTTPConnection
import json
from threading import Thread
import unittest

from skillmatch.server import SkillMatchServer
from tests.test_documents import docx_bytes


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SkillMatchServer(0)
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, method, path, payload=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = dict(headers or {})
        try:
            body = None
            if payload is not None:
                headers.setdefault("Content-Type", "application/json; charset=utf-8")
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            return response.status, dict(response.headers), response.read()
        finally:
            conn.close()

    def test_demo_can_be_analyzed_with_no_cache(self):
        status, headers, body = self.request("GET", "/api/demo")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", headers)
        status, headers, body = self.request("POST", "/api/analyze", json.loads(body))
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", headers)
        data = json.loads(body)
        statuses = {item["status"] for item in data["analysis"]["requirements"]}
        self.assertEqual(statuses, {"matched", "missing", "uncertain"})
        self.assertEqual(data["warnings"], [])

    def test_application_and_static_assets_are_served(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn(b"SkillMatch IA", body)
        for asset in ("/assets/styles.css", "/assets/app.js"):
            with self.subTest(asset=asset):
                status, _, body = self.request("GET", asset)
                self.assertEqual(status, 200)
                self.assertTrue(body)

    def test_file_analysis_and_manual_exclusion(self):
        cv = docx_bytes("Projets universitaires avec Python et Git dans une équipe de développement.")
        payload = {
            "file": {"name": "cv.docx", "content_base64": b64encode(cv).decode("ascii")},
            "offer_text": "Prérequis\nPython et Power BI.",
            "excluded": ["power_bi"],
        }
        status, _, body = self.request("POST", "/api/analyze", payload)
        self.assertEqual(status, 200)
        analysis = json.loads(body)["analysis"]
        self.assertEqual(analysis["score"], 100)
        self.assertEqual([item["id"] for item in analysis["excluded_requirements"]], ["power_bi"])

    def test_file_preview_alone_returns_no_store_and_filters_contact_data(self):
        document = docx_bytes('Courriel : exemple@example.test', 'Déploiement sur Sage X3.')
        payload = {'file': {'name': 'cv.docx', 'content_base64': b64encode(document).decode('ascii')}}
        status, headers, body = self.request('POST', '/api/read-cv', payload)
        self.assertEqual(status, 200, body)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(json.loads(body), {'text': 'Déploiement sur Sage X3.', 'warnings': []})
        status, _, _ = self.request('POST', '/api/read-cv', {**payload, 'offer_text': 'Autre champ'})
        self.assertEqual(status, 400)

    def test_invalid_or_conflicting_inputs_return_user_readable_errors(self):
        with_file = {"name": "cv.pdf", "content_base64": "bad?!"}
        for payload in [
            {"cv_text": "", "offer_text": "Python requis."},
            {"cv_text": "Projet avec Python.", "offer_text": "Python requis.", "file": with_file},
            {"offer_text": "Python requis.", "file": with_file},
            {"cv_text": "Projet avec Python.", "offer_text": "Python requis.", "excluded": "power_bi"},
        ]:
            with self.subTest(payload=payload):
                status, _, body = self.request("POST", "/api/analyze", payload)
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(body)["error"])

    def test_legacy_context_prompts_resubmission_of_documents(self):
        status, _, body = self.request("POST", "/api/analyze", {"context_token": "ancien-contexte-fastapi"})
        self.assertEqual(status, 410)
        self.assertTrue(json.loads(body)["error"])
        status, _, body = self.request("POST", "/api/analyze", {
            "cv_text": "J’ai automatisé la saisie avec Python.",
            "offer_text": "Prérequis : Python.",
            "reuse_analysis": True,
        })
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["analysis"]["score"], 100)
        self.assertNotIn("context_token", json.loads(body))

    def test_external_origin_and_asset_traversal_are_rejected(self):
        status, _, _ = self.request("GET", "/api/demo", headers={"Origin": "https://example.test"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("GET", "/assets/../engine.py")
        self.assertEqual(status, 404)

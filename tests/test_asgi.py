from base64 import b64encode
from collections import deque
from importlib.util import find_spec
import json
import unittest
from unittest.mock import patch

from skillmatch import __version__
from skillmatch.server import DEMO, MAX_BODY, REVIEW_DEMO, _analysis_payload
from tests.test_documents import docx_bytes


HAS_API = all(find_spec(package) is not None for package in ("fastapi", "cryptography"))
if HAS_API:
    from skillmatch.asgi import create_app


@unittest.skipUnless(HAS_API, "Installer requirements-api.txt pour tester l’interface FastAPI")
class AsgiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = create_app()

    async def request(
        self, method, url, *, payload=None, chunks=(), headers=(), client="127.0.0.1",
    ):
        path, _, query = url.partition("?")
        if payload is not None:
            chunks = (json.dumps(payload, ensure_ascii=False).encode("utf-8"),)
        headers = list(headers)
        if not any(name == b"host" for name, _ in headers):
            headers.append((b"host", b"127.0.0.1:8765"))
        if payload is not None:
            headers.extend((
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(chunks[0])).encode("ascii")),
            ))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query.encode("ascii"),
            "root_path": "",
            "headers": headers,
            "client": (client, 20000),
            "server": ("127.0.0.1", 8765),
        }
        events = []
        unread = deque(chunks or (b"",))
        reads = 0

        async def receive():
            nonlocal reads
            reads += 1
            if not unread:
                return {"type": "http.disconnect"}
            return {"type": "http.request", "body": unread.popleft(), "more_body": bool(unread)}

        async def send(message):
            events.append(message)

        await self.app(scope, receive, send)
        start = events[0]
        body = b"".join(item.get("body", b"") for item in events[1:])
        return start["status"], dict(start["headers"]), body, reads

    async def test_demo_analysis_matches_legacy_json_shape(self):
        for query, payload in (("", DEMO), ("?scenario=verification", REVIEW_DEMO)):
            with self.subTest(query=query):
                status, headers, body, _ = await self.request("GET", f"/api/demo{query}")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), payload)
                self.assertEqual(headers[b"cache-control"], b"no-store")
                status, headers, body, _ = await self.request("POST", "/api/analyze", payload=payload)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), _analysis_payload(payload))
                self.assertNotIn(b"set-cookie", headers)

    async def test_cv_preview_returns_the_filtered_text_without_analyzing_an_offer(self):
        file = {'name': 'cv.docx', 'content_base64': b64encode(docx_bytes(
            'Contact : exemple@example.test', 'Prévision des ventes sur Sage X3.',
        )).decode('ascii')}
        status, headers, body, _ = await self.request('POST', '/api/read-cv', payload={'file': file})
        self.assertEqual(status, 200, body)
        self.assertEqual(headers[b'cache-control'], b'no-store')
        self.assertEqual(json.loads(body), {'text': 'Prévision des ventes sur Sage X3.', 'warnings': []})
        status, _, body, _ = await self.request('POST', '/api/read-cv', payload={'file': None})
        self.assertEqual(status, 400, body)

    async def test_verification_and_file_import_remain_compatible(self):
        review = [{
            "id": "gestion_budget", "status": "matched",
            "excerpt": "Je suivais les dépenses et préparais les prévisions de coûts avec le responsable financier.",
        }]
        status, _, body, _ = await self.request(
            "POST", "/api/analyze", payload={**REVIEW_DEMO, "review": review},
        )
        self.assertEqual(status, 200)
        analysis = json.loads(body)["analysis"]
        self.assertEqual((analysis["review"]["automatic_score"], analysis["score"]), (43, 86))
        group = next(item for item in analysis["requirements"] if item.get("alternatives"))
        self.assertEqual({item["name"] for item in group["alternatives"]}, {"Python", "R"})

        cv = docx_bytes("Projet universitaire : développement de scripts Python et requêtes SQL.")
        payload = {
            "file": {"name": "cv.docx", "content_base64": b64encode(cv).decode("ascii")},
            "offer_text": "Prérequis\nPython et Power BI.",
            "excluded": ["power_bi"],
        }
        status, _, body, _ = await self.request("POST", "/api/analyze", payload=payload)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), _analysis_payload(payload))

    async def test_semantic_shape_is_preserved(self):
        class SemanticExample:
            def enrich(self, cv, analysis):
                analysis["semantic"] = {"state": "ready", "hints": 1}
                target = next(item for item in analysis["requirements"] if item["id"] == "gestion_budget")
                target["semantic_hint"] = {"excerpt": cv.splitlines()[-1], "method": "minilm"}

        semantic = SemanticExample()
        self.app = create_app(semantic)
        status, _, body, _ = await self.request("POST", "/api/analyze", payload=REVIEW_DEMO)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), _analysis_payload(REVIEW_DEMO, semantic))

    async def test_context_recalculates_without_reading_documents_again(self):
        status, _, body, _ = await self.request(
            "POST", "/api/analyze", payload={**REVIEW_DEMO, "reuse_analysis": True},
        )
        self.assertEqual(status, 200)
        token = json.loads(body)["context_token"]
        review = [{
            "id": "gestion_budget", "status": "matched",
            "excerpt": "Je suivais les dépenses et préparais les prévisions de coûts avec le responsable financier.",
        }]
        with patch("skillmatch.server.analyze", side_effect=AssertionError("Analyse initiale relancée.")):
            status, _, body, _ = await self.request(
                "POST", "/api/analyze", payload={"context_token": token, "review": review},
            )
        self.assertEqual(status, 200)
        result = json.loads(body)
        expected = _analysis_payload({**REVIEW_DEMO, "review": review})
        self.assertEqual({key: result[key] for key in ("analysis", "warnings")}, expected)
        self.assertEqual(result["analysis"]["score"], 86)
        self.assertNotIn("context_token", result)

        replacement = "A" if token[0] != "A" else "B"
        for unusable in (replacement + token[1:], "invalide"):
            with self.subTest(unusable=unusable[:8]):
                status, headers, body, _ = await self.request(
                    "POST", "/api/analyze", payload={"context_token": unusable},
                )
                self.assertEqual(status, 410)
                self.assertEqual(headers[b"cache-control"], b"no-store")
                self.assertIn("error", json.loads(body))
        self.app = create_app()
        status, _, _, _ = await self.request("POST", "/api/analyze", payload={"context_token": token})
        self.assertEqual(status, 410)

    async def test_assets_docs_and_openapi_are_local(self):
        for path in ("/", "/assets/styles.css", "/assets/app.js", "/api/docs", "/api/docs.js", "/api/openapi.json"):
            with self.subTest(path=path):
                status, headers, body, _ = await self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertEqual(headers[b"cache-control"], b"no-store")
                self.assertIn(b"frame-ancestors 'none'", headers[b"content-security-policy"])
                self.assertEqual(headers[b"x-content-type-options"], b"nosniff")
        status, _, _, _ = await self.request("GET", "/assets/../engine.py")
        self.assertEqual(status, 404)
        status, _, body, _ = await self.request("HEAD", "/assets/styles.css")
        self.assertEqual((status, body), (200, b""))

        _, _, body, _ = await self.request("GET", "/api/openapi.json")
        spec = json.loads(body)
        self.assertEqual(spec["info"]["version"], __version__)
        endpoint = spec["paths"]["/api/analyze"]["post"]
        request_schema = endpoint["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(request_schema["$ref"], "#/components/schemas/AnalyzeRequest")
        self.assertIn("review", spec["components"]["schemas"]["AnalyzeRequest"]["properties"])
        self.assertIn("context_token", spec["components"]["schemas"]["AnalyzeRequest"]["properties"])
        self.assertIn("alternatives", spec["components"]["schemas"]["Requirement"]["properties"])
        self.assertIn("410", endpoint["responses"])
        self.assertNotIn("422", endpoint["responses"])

    async def test_rejects_external_client_host_and_origin(self):
        for settings in (
            {"client": "192.0.2.40"},
            {"headers": ((b"host", b"external.test:8765"),)},
            {"headers": ((b"host", b"localhost:9000"),)},
            {"headers": ((b"host", b"localhost:8765"), (b"host", b"localhost:8765"))},
            {"headers": ((b"origin", b"http://localhost:8765"),)},
            {"headers": ((b"origin", b"https://external.test"),)},
        ):
            with self.subTest(settings=settings):
                status, headers, body, _ = await self.request("GET", "/api/docs", **settings)
                self.assertEqual(status, 403)
                self.assertEqual(headers[b"cache-control"], b"no-store")
                self.assertIn("error", json.loads(body))
        headers = ((b"host", b"localhost:8765"), (b"origin", b"http://localhost:8765"))
        status, _, _, _ = await self.request("GET", "/api/demo", headers=headers)
        self.assertEqual(status, 200)

    async def test_protocol_rejections_read_no_body(self):
        content_type = (b"content-type", b"application/json")
        cases = (
            (411, [content_type]),
            (411, [content_type, (b"content-length", b"NaN")]),
            (411, [content_type, (b"content-length", b"1"), (b"content-length", b"1")]),
            (413, [content_type, (b"content-length", str(MAX_BODY + 1).encode("ascii"))]),
            (415, [content_type, (b"transfer-encoding", b"chunked")]),
            (415, [(b"content-type", b"text/plain"), (b"content-length", b"2")]),
        )
        for expected, headers in cases:
            with self.subTest(expected=expected, headers=headers):
                status, _, body, reads = await self.request(
                    "POST", "/api/analyze", headers=headers, chunks=(b"{}",),
                )
                self.assertEqual((status, reads), (expected, 0))
                self.assertIn("error", json.loads(body))

    async def test_streaming_body_stops_before_exceeding_limit(self):
        headers = ((b"content-type", b"application/json"), (b"content-length", b"16"))
        with patch("skillmatch.asgi.MAX_BODY", 16):
            status, _, body, reads = await self.request(
                "POST", "/api/analyze", headers=headers, chunks=(b"12345678", b"123456789", b"ignored"),
            )
        self.assertEqual((status, reads), (413, 2))
        self.assertIn("error", json.loads(body))

        status, _, body, _ = await self.request("POST", "/api/analyze", headers=headers, chunks=(b"{}",))
        self.assertEqual(status, 400)
        self.assertIn("taille déclarée", json.loads(body)["error"])

    async def test_errors_do_not_echo_private_input(self):
        secret = b"secret@example.test"
        malformed = b'{"cv_text":"' + secret
        headers = ((b"content-type", b"application/json"), (b"content-length", str(len(malformed)).encode("ascii")))
        status, _, body, _ = await self.request("POST", "/api/analyze", chunks=(malformed,), headers=headers)
        self.assertEqual(status, 400)
        self.assertNotIn(secret, body)

        payload = {**DEMO, "cv_text": {"unexpected": secret.decode("ascii")}}
        status, _, body, _ = await self.request("POST", "/api/analyze", payload=payload)
        self.assertEqual(status, 400)
        self.assertNotIn(secret, body)

        with patch("skillmatch.asgi._analysis_payload", side_effect=RuntimeError(secret.decode("ascii"))):
            status, headers, body, _ = await self.request("POST", "/api/analyze", payload=DEMO)
        self.assertEqual(status, 500)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertNotIn(secret, body)

        invalid_result = _analysis_payload(DEMO)
        invalid_result["analysis"]["score"] = secret.decode("ascii")
        with patch("skillmatch.asgi._analysis_payload", return_value=invalid_result):
            status, headers, body, _ = await self.request("POST", "/api/analyze", payload=DEMO)
        self.assertEqual(status, 500)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertNotIn(secret, body)


if __name__ == "__main__":
    unittest.main()

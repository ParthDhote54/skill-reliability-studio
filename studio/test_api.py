"""Backend contracts exercised with a temporary review store."""

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from studio import server


class StudioApi(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for name, value in (
            ("DB", Path(self.temp.name) / "reviews.sqlite"),
            ("PUBLIC", False),
            ("MODE", None),
        ):
            mock = patch.object(server, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        server.rows_for.cache_clear()
        self.addCleanup(server.rows_for.cache_clear)
        self.client = TestClient(
            server.app, base_url="http://localhost", client=("127.0.0.1", 1234)
        )

    def test_deterministic_real_evidence_and_unknown_tags(self):
        description = "✨ Required: Python and Excel. Tableau is optional."
        response = self.client.post(
            "/api/extract", json={"description": description, "predictions": "Analytics;Excel"}
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["calls"], 0)
        self.assertEqual(
            [s["skill"] for s in result["skills"]], ["Microsoft Excel", "Python", "Tableau"]
        )
        for item in result["skills"]:
            span = item["span"]
            self.assertEqual(description[span["start"] : span["end"]], item["evidence"])
        self.assertEqual(result["rejected"][0]["reason"], "outside taxonomy")
        self.assertEqual(
            self.client.post("/api/extract", json={"description": "  "}).status_code, 422
        )
        self.assertEqual(
            self.client.post(
                "/api/extract", json={"description": description, "mode": "hybrid"}
            ).status_code,
            403,
        )

    def test_review_records_append_without_changing_reference(self):
        route = "/api/reviews/JD001"
        initial = self.client.get(route).json()
        self.assertIsNone(initial["reference"])
        body = {
            "version": 0,
            "action": "blind",
            "skills": [],
            "reviewer": "tester",
            "comment": "Reviewed source independently.",
        }
        blind = self.client.post(route, json=body)
        self.assertEqual(blind.status_code, 200)
        item = blind.json()
        self.assertTrue(item["reference"])
        self.assertEqual(item["events"][0]["version"], 1)
        self.assertEqual(self.client.post(route, json=body).status_code, 409)
        self.assertEqual(
            self.client.post(route, json={**body, "action": "accept", "version": 1}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                route, json={**body, "action": "accept", "version": 1, "attested": True}
            ).status_code,
            200,
        )
        latest = self.client.get(route).json()["events"][-1]
        self.assertEqual(latest["stage"], "completed")
        self.assertEqual(latest["version"], 2)
        self.assertIn(
            '"source":"human_reviewed"', self.client.get("/api/reviews/export.jsonl").text
        )

    def test_public_and_cross_origin_mutation_boundaries(self):
        self.assertEqual(
            self.client.post(
                "/api/reviews/JD001", json={}, headers={"Origin": "https://foreign.invalid"}
            ).status_code,
            403,
        )
        with patch.object(server, "PUBLIC", True):
            self.assertEqual(self.client.get("/api/records?sample=development").status_code, 404)
            self.assertFalse(self.client.get("/api/errors").json()["original"])
            self.assertEqual(self.client.get("/api/reviews").status_code, 403)
            self.assertEqual(self.client.get("/api/reviews/JD001").status_code, 403)
            text = " ".join(row["text"] for row in self.client.get("/api/documents").json())
            self.assertNotIn("Kosha Fintech", text)
            self.assertEqual(len(self.client.get("/api/records?sample=holdout").json()), 12)

    def test_transport_size_schema_and_error_redaction(self):
        for data in ({}, {"description": 1}, {"description": "a" * 12001}):
            reply = self.client.post("/api/extract", json=data)
            self.assertEqual(reply.status_code, 422)
            self.assertEqual(set(reply.json()), {"detail"})
        self.assertEqual(self.client.post("/api/extract", content=b"{").status_code, 422)
        reply = self.client.post("/api/extract", content=iter([b"a" * 120000, b"b" * 120000]))
        self.assertEqual(reply.status_code, 413)
        self.assertEqual(self.client.get("/api/reviews/unknown").status_code, 404)

    def test_private_records_require_local_host_and_peer(self):
        remote = TestClient(server.app, base_url="http://localhost", client=("192.0.2.5", 1234))
        for client in (remote, self.client):
            headers = {"Host": "nonlocal.invalid"} if client is self.client else {}
            self.assertEqual(
                client.get("/api/records?sample=development", headers=headers).status_code, 403
            )
            self.assertEqual(client.get("/api/errors", headers=headers).status_code, 403)

    def test_database_failure_and_artifact_failure_are_recoverable(self):
        for function, route, exc in (
            ("open_db", "/api/reviews/JD001", sqlite3.OperationalError("private database path")),
            ("experiments", "/api/summary", FileNotFoundError("private benchmark path")),
        ):
            with patch.object(server, function, side_effect=exc):
                reply = self.client.get(route)
                self.assertEqual(reply.status_code, 503)
                self.assertNotIn("private", reply.text)
                self.assertIn("X-Request-ID", reply.headers)
            self.assertEqual(self.client.get(route).status_code, 200)

    def test_concurrent_write_backup_and_legacy_attestation(self):
        path = "/api/reviews/JD001"
        data = {
            "version": 0,
            "action": "blind",
            "reviewer": "reviewer",
            "comment": "Reviewed",
            "skills": [],
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(
                pool.map(lambda _: self.client.post(path, json=data).status_code, range(2))
            )
        self.assertEqual(sorted(codes), [200, 409])
        backup = server.DB.with_name("backup.sqlite")
        with closing(server.open_db()) as db, closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)
            db.execute(
                "INSERT INTO events(jd_id,stage,payload,created) VALUES (?,?,?,?)",
                ("JD001", "completed", json.dumps(data), "2026-12-25"),
            )
            db.commit()
        self.assertEqual(self.client.get(path).json()["events"][-1]["stage"], "flagged")
        self.assertEqual(self.client.get("/api/reviews/export.jsonl").text, "")
        with patch.object(server, "DB", backup):
            resumed = self.client.get(path).json()
            self.assertEqual(len(resumed["events"]), 1)
            self.assertEqual(resumed["events"][0]["stage"], "annotated")

    def test_review_validation_and_readonly_provider_behavior(self):
        source = self.client.get("/api/reviews/JD001").json()["description"]
        payload = {
            "version": 0,
            "action": "blind",
            "reviewer": "r01",
            "comment": "Reviewed",
            "skills": [{"skill": "Unlisted skill", "modality": "required", "evidence": source}],
        }
        self.assertEqual(self.client.post("/api/reviews/JD001", json=payload).status_code, 422)
        skill = {"skill": "Python", "modality": "required", "evidence": source}
        self.assertEqual(
            self.client.post(
                "/api/reviews/JD001", json={**payload, "skills": [skill, skill]}
            ).status_code,
            422,
        )
        with (
            patch.object(server, "MODE", "hybrid"),
            patch.object(server, "provider_extract", side_effect=OSError("private token")),
        ):
            result = self.client.post(
                "/api/extract", json={"description": "Required: SQL.", "mode": "hybrid"}
            )
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("token", result.text)
            self.assertEqual(
                self.client.post(
                    "/api/extract", json={"description": "Required: SQL."}
                ).status_code,
                200,
            )

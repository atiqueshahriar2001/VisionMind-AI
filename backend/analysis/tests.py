import json
import hashlib
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from analysis.management.commands.run_worker import claim, run_job, run_question
from analysis.models import Job, Question
from analysis.storage import load_context, save_context
from analysis.views import username_rate_key

@override_settings(SECURE_SSL_REDIRECT=False)
class WorkspaceTests(APITestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.tmp.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.tmp.cleanup)
        self.alice = get_user_model().objects.create_user(
            username="alice",
            password="strongpass234!",
        )
        self.bob = get_user_model().objects.create_user(
            username="bob",
            password="strongpass234!",
        )
        self.client.force_login(self.alice)

    def create_job(self):
        r = self.client.post(
            "/api/jobs/",
            {
                "kind": "video",
                "file": SimpleUploadedFile("clip.mp4", b"explicit mock input"),
                "config": json.dumps(
                    {"models": ["ucf101", "unknown"], "frames": 100, "clip": True}
                ),
            },
            format="multipart",
        )
        self.assertEqual(r.status_code, 201, r.data)
        return Job.objects.get(pk=r.data["id"])

    def test_upload_queue_persistence_and_owner(self):
        j = self.create_job()
        self.assertEqual(j.config["frames"], 32)
        self.assertEqual(j.config["models"], ["ucf101"])
        self.assertEqual(claim().pk, j.pk)
        j.refresh_from_db()
        self.assertEqual(j.state, "running")
        sample = {
            "kind": "video",
            "info": {"duration": 5},
            "summary": "Simulated test fixture",
        }
        with patch("engine.analyze_video", return_value=(sample, None)), patch(
            "engine.release"
        ):
            run_job(j)
        j.refresh_from_db()
        self.assertEqual(j.state, "complete")
        self.assertEqual(j.report["summary"], "Simulated test fixture")
        self.assertEqual(self.client.get(f"/api/jobs/{j.pk}/report/").status_code, 200)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get("/api/jobs/").data, [])
        self.assertEqual(self.client.get(f"/api/jobs/{j.pk}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/jobs/{j.pk}/").status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.delete(f"/api/jobs/{j.pk}/").status_code, 204)
        self.assertFalse(Job.objects.filter(pk=j.pk).exists())

    def test_persistent_question_queue(self):
        import numpy as np

        j = self.create_job()
        ctx = {
            "emb": np.ones((2, 3), dtype=np.float32),
            "frames": [np.zeros((8, 8, 3), dtype=np.uint8)] * 2,
            "times": [0.0, 1.0],
            "options": {},
        }
        self.assertTrue(save_context(j.id, ctx))
        self.assertEqual(load_context(j.id)["emb"].shape, (2, 3))
        Job.objects.filter(pk=j.pk).update(
            state="complete",
            progress=100,
            context_ready=True,
            report={"kind": "video", "summary": "Test"},
        )
        r = self.client.post(
            f"/api/jobs/{j.pk}/ask/",
            {"question": "What is visible?", "verify": True},
            format="json",
        )
        self.assertEqual(r.status_code, 201, r.data)
        q = claim()
        self.assertIsInstance(q, Question)
        with patch(
            "engine.ask_video",
            return_value={"answer": "Simulated answer", "retrieved": []},
        ), patch("engine.release"):
            run_question(q)
        q.refresh_from_db()
        self.assertEqual(q.state, "complete")
        r = self.client.get(f"/api/jobs/{j.pk}/")
        self.assertEqual(r.data["questions"][0]["result"]["answer"], "Simulated answer")

    def test_other_user_cannot_access_report_or_ask(self):
        j = self.create_job()

        Job.objects.filter(pk=j.pk).update(
            state="complete",
            progress=100,
            context_ready=True,
            report={"kind": "video", "summary": "Test"},
        )

        self.client.force_login(self.bob)

        report_response = self.client.get(
            f"/api/jobs/{j.pk}/report/"
        )
        self.assertEqual(report_response.status_code, 404)

        ask_response = self.client.post(
            f"/api/jobs/{j.pk}/ask/",
            {"question": "What is visible?"},
            format="json",
        )
        self.assertEqual(ask_response.status_code, 404)

    def test_invalid_upload(self):
        r = self.client.post(
            "/api/jobs/",
            {"kind": "video", "file": SimpleUploadedFile("bad.exe", b"x")},
            format="multipart",
        )
        self.assertEqual(r.status_code, 400)

    def test_auth_csrf(self):
        c = APIClient(enforce_csrf_checks=True)

        self.assertEqual(c.get("/api/jobs/").status_code, 403)
        self.assertEqual(
            c.post(
                "/api/auth/login/",
                {"username": "alice", "password": "strongpass234!"},
                format="json",
            ).status_code,
            403,
        )
        me = c.get("/api/auth/me/")
        token = me.cookies["csrftoken"].value
        with patch(
            "analysis.views.verify_turnstile",
            return_value=True,
        ):
            r = c.post(
                "/api/auth/login/",
                {"username": "alice", "password": "strongpass234!"},
                format="json",
                HTTP_X_CSRFTOKEN=token,
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.get("/api/jobs/").status_code, 200)

    def test_login_rate_limit(self):
        username = "rate-limit-login-test"
        ip = "192.0.2.101"
        key = username_rate_key(username, ip)
        cache.delete(key)

        with patch("analysis.views.verify_turnstile", return_value=True):
            for _ in range(5):
                response = self.client.post(
                    "/api/auth/login/",
                    {"username": username, "password": "wrong-password"},
                    format="json",
                    HTTP_X_REAL_IP=ip,
                )
                self.assertEqual(response.status_code, 400)

            response = self.client.post(
                "/api/auth/login/",
                {"username": username, "password": "wrong-password"},
                format="json",
                HTTP_X_REAL_IP=ip,
            )
            self.assertEqual(response.status_code, 429)

        cache.delete(key)

    def test_registration_rate_limit(self):
        ip = "192.0.2.102"
        digest = hashlib.sha256(ip.encode("utf-8")).hexdigest()
        key = f"auth:register:ip:{digest}"
        cache.delete(key)

        with patch("analysis.views.verify_turnstile", return_value=True):
            for _ in range(5):
                response = self.client.post(
                    "/api/auth/register/",
                    {
                        "username": "rate-limit-register-test",
                        "password": "x",
                    },
                    format="json",
                    HTTP_X_REAL_IP=ip,
                )
                self.assertEqual(response.status_code, 400)

            response = self.client.post(
                "/api/auth/register/",
                {
                    "username": "rate-limit-register-test",
                    "password": "x",
                },
                format="json",
                HTTP_X_REAL_IP=ip,
            )
            self.assertEqual(response.status_code, 429)

        cache.delete(key)

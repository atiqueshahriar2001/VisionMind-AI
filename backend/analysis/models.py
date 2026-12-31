import uuid
from pathlib import Path

from django.conf import settings
from django.db import models


def upload_path(instance, filename):
    return f"uploads/{instance.id}{Path(filename).suffix.lower()}"


class Job(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vision_jobs",
    )
    kind = models.CharField(
        max_length=10,
        choices=[("video", "Video"), ("skeleton", "Skeleton")],
    )
    filename = models.CharField(max_length=255)
    source = models.FileField(upload_to=upload_path, max_length=500)
    config = models.JSONField(default=dict)
    state = models.CharField(max_length=16, default="queued", db_index=True)
    stage = models.CharField(max_length=255, default="Waiting for inference")
    progress = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    report = models.JSONField(null=True, blank=True)
    context_ready = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]
        indexes = [
            models.Index(fields=["owner", "-created"], name="job_owner_created"),
        ]


class Question(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="questions")
    question = models.CharField(max_length=500)
    verify = models.BooleanField(default=True)
    state = models.CharField(max_length=16, default="queued", db_index=True)
    stage = models.CharField(max_length=255, default="Waiting for reasoning")
    progress = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    result = models.JSONField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created"]

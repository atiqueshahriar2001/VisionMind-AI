import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import analysis.models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="Job",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "owner",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vision_jobs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[("video", "Video"), ("skeleton", "Skeleton")],
                        max_length=10,
                    ),
                ),
                ("filename", models.CharField(max_length=255)),
                (
                    "source",
                    models.FileField(
                        max_length=500,
                        upload_to=analysis.models.upload_path,
                    ),
                ),
                ("config", models.JSONField(default=dict)),
                (
                    "state",
                    models.CharField(db_index=True, default="queued", max_length=16),
                ),
                (
                    "stage",
                    models.CharField(default="Waiting for inference", max_length=255),
                ),
                ("progress", models.PositiveSmallIntegerField(default=0)),
                ("error", models.TextField(blank=True, default="")),
                ("report", models.JSONField(blank=True, null=True)),
                ("context_ready", models.BooleanField(default=False)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("updated", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-created"],
                "indexes": [
                    models.Index(
                        fields=["owner", "-created"],
                        name="job_owner_created",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="Question",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "job",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="questions",
                        to="analysis.job",
                    ),
                ),
                ("question", models.CharField(max_length=500)),
                ("verify", models.BooleanField(default=True)),
                (
                    "state",
                    models.CharField(db_index=True, default="queued", max_length=16),
                ),
                (
                    "stage",
                    models.CharField(default="Waiting for reasoning", max_length=255),
                ),
                ("progress", models.PositiveSmallIntegerField(default=0)),
                ("error", models.TextField(blank=True, default="")),
                ("result", models.JSONField(blank=True, null=True)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("updated", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["created"]},
        ),
    ]

import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

import engine
from analysis.models import Job, Question
from analysis.storage import load_context, remove_context, save_context

LOCK_ID = 381731871


def update(obj, **fields):
    type(obj).objects.filter(pk=obj.pk).update(**fields, updated=timezone.now())


def claim():
    with transaction.atomic():
        j = (
            Job.objects.select_for_update(skip_locked=True)
            .filter(state="queued")
            .order_by("created")
            .first()
        )
        if j:
            update(j, state="running", stage="Starting inference")
            return j
        candidate = (
            Question.objects.filter(state="queued")
            .order_by("created")
            .values("id", "job_id")
            .first()
        )
        if candidate:
            parent = (
                Job.objects.select_for_update(skip_locked=True)
                .filter(id=candidate["job_id"])
                .first()
            )
            if parent:
                q = (
                    Question.objects.select_for_update(skip_locked=True)
                    .filter(id=candidate["id"], state="queued")
                    .first()
                )
                if q:
                    update(q, state="running", stage="Starting reasoning")
                    return q


def run_job(j):
    start = time.monotonic()

    def progress(p, s):
        update(j, progress=p, stage=s)

    try:
        if j.kind == "video":
            report, ctx = engine.analyze_video(j.source.path, j.config, progress)
            ready = save_context(j.id, ctx)
        else:
            from skeleton import run

            report = run(j.source.path, progress)
            ready = False
            report["analysis_seconds"] = round(time.monotonic() - start, 1)
        report["filename"] = j.filename
        update(
            j,
            state="complete",
            progress=100,
            stage="Analysis complete",
            report=report,
            context_ready=ready,
        )
    except Exception as e:
        remove_context(j.id)
        update(
            j,
            state="error",
            stage="Analysis failed",
            error=f"{type(e).__name__}: {str(e)[:500]}",
        )
    finally:
        engine.release()


def run_question(q):
    def progress(p, s):
        update(q, progress=p, stage=s)

    try:
        result = engine.ask_video(
            q.job.report,
            load_context(q.job_id),
            q.question,
            q.verify,
            progress,
        )
        update(
            q,
            state="complete",
            progress=100,
            stage="Answer complete",
            result=result,
        )
    except Exception as e:
        update(
            q,
            state="error",
            stage="Reasoning failed",
            error=f"{type(e).__name__}: {str(e)[:500]}",
        )
    finally:
        engine.release()


class Command(BaseCommand):
    help = "Run the local CPU-first inference queue. Only one worker is allowed."

    def handle(self, *args, **kwargs):
        with connection.cursor() as c:
            c.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
            if not c.fetchone()[0]:
                raise CommandError("Another inference worker is running.")
        try:
            for model in (Job, Question):
                model.objects.filter(state="running").update(
                    state="error",
                    stage="Interrupted",
                    error="Worker stopped during inference; submit again.",
                    updated=timezone.now(),
                )
            self.stdout.write(
                self.style.SUCCESS("VisionMind worker ready — one inference task at a time.")
            )
            while True:
                obj = claim()
                if obj is None:
                    time.sleep(1)
                    continue
                if isinstance(obj, Job):
                    run_job(obj)
                else:
                    run_question(obj)
        except KeyboardInterrupt:
            self.stdout.write("Worker stopped.")
        finally:
            with connection.cursor() as c:
                c.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])

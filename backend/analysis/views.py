import json
import os
import requests
import hashlib

from pathlib import Path
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_POST
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

import engine

from .models import Job, Question
from .serializers import JobListSerializer, JobSerializer, QuestionSerializer
from .storage import remove_context

def increment_auth_counter(key, timeout):
    cache.add(key, 0, timeout=timeout)
    try:
        return cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout=timeout)
        return cache.get(key, 1)

def username_rate_key(username, ip):
    normalized = str(username).strip().casefold()
    value = f"{normalized}:{ip}"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"auth:login:failed:{digest}"

def visitor_ip(request):
    return (
        request.META.get("HTTP_X_REAL_IP")
        or request.META.get("REMOTE_ADDR", "unknown")
    )

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

def verify_turnstile(token, request):
    if not settings.TURNSTILE_ENABLED:
        return True

    secret = settings.TURNSTILE_SECRET_KEY

    if not secret or not isinstance(token, str) or not token.strip():
        return False

    try:
        response = requests.post(
            TURNSTILE_VERIFY_URL,
            data={
                "secret": secret,
                "response": token,
            },
            timeout=10,
        )
        response.raise_for_status()
        result = response.json()

        if not isinstance(result, dict):
            return False

        return (
           result.get("success") is True
           and result.get("hostname") == "visionmind-ai.online"
        )

    except (requests.RequestException, ValueError):
        return False


VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".mpg", ".mpeg", ".m4v", ".flv"}


def options(raw):
    def n(key, default, lo, hi):
        try:
            return min(hi, max(lo, int(raw.get(key, default))))
        except (TypeError, ValueError):
            return default

    m = raw.get("models", [])
    return {
        "frames": n("frames", 16, 8, 32),
        "clips": n("clips", 2, 1, 4),
        "keyframes": n("keyframes", 4, 2, 6),
        **{k: raw.get(k) is True for k in ("clip", "blip", "yolos", "qwen")},
        "models": [
            k
            for k in ("ucf101", "dcsass", "kinetics400")
            if isinstance(m, list) and k in m
        ],
    }


@ensure_csrf_cookie
def me(request):
    user = (
        {"id": request.user.id, "username": request.user.get_username()}
        if request.user.is_authenticated
        else None
    )
    return JsonResponse({"user": user})


def body(request):
    try:
        data = json.loads(request.body)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


@csrf_protect
@require_POST
def signin(request):
    data = body(request)

    if not verify_turnstile(data.get("turnstileToken"), request):
        return JsonResponse(
            {"error": "Security verification failed. Please try again."},
            status=400,
        )

    username = data.get("username", "")
    counter_key = username_rate_key(username, visitor_ip(request))

    if cache.get(counter_key, 0) >= 5:
        return JsonResponse(
            {"error": "Too many failed login attempts. Please try again in 15 minutes."},
            status=429,
        )

    user = authenticate(
        request,
        username=username,
        password=data.get("password", ""),
    )

    if user is None:
        increment_auth_counter(counter_key, 15 * 60)
        return JsonResponse(
            {"error": "Invalid username or password."},
            status=400,
        )

    cache.delete(counter_key)
    login(request, user)
    return JsonResponse({"user": {"id": user.id, "username": user.username}})


@csrf_protect
@require_POST
def signup(request):
    data = body(request)

    if not verify_turnstile(data.get("turnstileToken"), request):
        return JsonResponse(
            {"error": "Security verification failed. Please try again."},
            status=400,
        )

    ip_digest = hashlib.sha256(visitor_ip(request).encode("utf-8")).hexdigest()
    signup_key = f"auth:register:ip:{ip_digest}"

    if cache.get(signup_key, 0) >= 5:
        return JsonResponse(
            {"error": "Too many registration attempts. Please try again later."},
            status=429,
        )

    increment_auth_counter(signup_key, 60 * 60)

    name = str(data.get("username", "")).strip()
    pw = str(data.get("password", ""))
    User = get_user_model()
    u = User(username=name)
    try:
        u.full_clean(exclude=["password"])
        validate_password(pw, u)
        u.set_password(pw)
        u.save()
    except (ValidationError, IntegrityError) as e:
        message = "; ".join(getattr(e, "messages", ["Username already exists."]))
        return JsonResponse({"error": message}, status=400)
    login(request, u)
    return JsonResponse({"user": {"id": u.id, "username": u.username}}, status=201)


@csrf_protect
@require_POST
def signout(request):
    logout(request)
    return JsonResponse({"ok": True})


@api_view(["GET"])
def status(request):
    return Response(engine.readiness())


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser])
def jobs(request):
    if request.method == "GET":
        items = Job.objects.filter(owner=request.user)[:100]
        return Response(JobListSerializer(items, many=True).data)
    f = request.FILES.get("file")
    kind = request.data.get("kind")
    if not f or kind not in ("video", "skeleton"):
        return Response({"error": "Choose file and valid input type."}, status=400)
    if not 0 < f.size <= 500 * 1024 * 1024:
        return Response({"error": "File must be 1 byte to 500 MB."}, status=413)
    allowed_ext = VIDEO_EXT if kind == "video" else {".mat", ".npy"}
    if Path(f.name).suffix.lower() not in allowed_ext:
        return Response({"error": "Unsupported input format."}, status=400)
    try:
        raw = json.loads(request.data.get("config", "{}"))
        if not isinstance(raw, dict):
            raise ValueError()
    except (ValueError, TypeError):
        return Response({"error": "Invalid configuration."}, status=400)
    job = Job.objects.create(
        owner=request.user,
        kind=kind,
        filename=Path(f.name).name[:255],
        source=f,
        config=options(raw),
    )
    return Response(JobListSerializer(job).data, status=201)


@api_view(["GET", "DELETE"])
def job_detail(request, id):
    if request.method == "GET":
        j = get_object_or_404(
            Job.objects.prefetch_related("questions"),
            id=id,
            owner=request.user,
        )
        return Response(JobSerializer(j).data)
    with transaction.atomic():
        j = get_object_or_404(
            Job.objects.select_for_update(),
            id=id,
            owner=request.user,
        )
        if j.state == "running" or j.questions.filter(state="running").exists():
            return Response(
                {"error": "Wait for active inference before deleting."},
                status=409,
            )
        source = j.source
        job_id = j.id
        j.delete()
        transaction.on_commit(lambda: (source.delete(save=False), remove_context(job_id)))
    return Response(status=204)


@api_view(["POST"])
def ask(request, id):
    q = str(request.data.get("question", "")).strip()
    if not q or len(q) > 500:
        return Response({"error": "Enter a question of 1–500 characters."}, status=400)
    with transaction.atomic():
        j = get_object_or_404(
            Job.objects.select_for_update(),
            id=id,
            owner=request.user,
            state="complete",
            kind="video",
        )
        if not j.context_ready:
            return Response(
                {"error": "Successful CLIP inference is required."},
                status=409,
            )
        if j.questions.filter(state__in=["queued", "running"]).exists():
            return Response({"error": "A question is already pending."}, status=409)
        if j.questions.count() >= 100:
            return Response({"error": "Question limit reached."}, status=409)
        a = Question.objects.create(
            job=j,
            question=q,
            verify=request.data.get("verify", True) is True,
        )
    return Response(QuestionSerializer(a).data, status=201)


@api_view(["GET"])
def report(request, id):
    j = get_object_or_404(Job, id=id, owner=request.user, state="complete")
    return Response(
        {**j.report, "questions": QuestionSerializer(j.questions, many=True).data}
    )

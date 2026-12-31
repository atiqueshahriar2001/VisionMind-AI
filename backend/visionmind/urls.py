import mimetypes

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.urls import path, re_path

from analysis import views


def frontend(request, asset=""):
    root = settings.FRONTEND_DIST.resolve()
    target = (root / (asset or "index.html")).resolve()
    if not target.is_relative_to(root):
        raise Http404
    if not target.is_file():
        if asset:
            raise Http404
        return HttpResponse(
            "Frontend is not built. Run npm run build.",
            status=503,
        )
    content_type = {
        ".js": "application/javascript",
        ".css": "text/css",
        ".html": "text/html",
    }.get(target.suffix, mimetypes.guess_type(str(target))[0] or "application/octet-stream")
    return FileResponse(target.open("rb"), content_type=content_type)


urlpatterns = [
    path("api/auth/me/", views.me),
    path("api/auth/login/", views.signin),
    path("api/auth/register/", views.signup),
    path("api/auth/logout/", views.signout),
    path("api/status/", views.status),
    path("api/jobs/", views.jobs),
    path("api/jobs/<uuid:id>/", views.job_detail),
    path("api/jobs/<uuid:id>/ask/", views.ask),
    path("api/jobs/<uuid:id>/report/", views.report),
    path("", frontend),
    re_path(r"^(?P<asset>assets/[^/]+)$", frontend),
]

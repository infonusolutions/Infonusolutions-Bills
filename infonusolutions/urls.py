"""Root URL configuration for the Infonusolutions Billing PWA."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve as static_serve

from billing.views import manifest, service_worker

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("billing.urls")),

    # PWA endpoints served from /static so the service worker scope is "/"
    path("manifest.json", manifest, name="manifest"),
    path("sw.js", service_worker, name="service_worker"),
    path("favicon.ico", RedirectView.as_view(url="/static/icons/icon-192.png", permanent=False)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # No reverse proxy in production (e.g. PythonAnywhere) maps /media/ for us,
    # so the company logo and saved quotation PDFs are served by Django itself.
    urlpatterns += [
        re_path(
            r"^media/(?P<path>.*)$",
            static_serve,
            {"document_root": settings.MEDIA_ROOT},
        )
    ]

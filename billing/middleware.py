"""Login gate for the whole app.

Every request must come from an authenticated session, except the login/logout
views, Django admin (which has its own login), static assets, media files
(the company logo is e-mailed to customers, who have no session) and the PWA
endpoints (`/sw.js`, `/manifest.json`, `/favicon.ico`).

`/api/*` requests get a `401 JSON` body instead of a redirect so the POS
fetch() calls fail cleanly rather than parsing the login HTML.
"""
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponseRedirect, JsonResponse

EXEMPT_PREFIXES = ("/login/", "/logout/", "/admin/", "/static/", "/media/")
EXEMPT_EXACT = ("/sw.js", "/manifest.json", "/favicon.ico")


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.path in EXEMPT_EXACT
            or request.path.startswith(EXEMPT_PREFIXES)
            or getattr(request, "user", None) is not None and request.user.is_authenticated
        ):
            return self.get_response(request)

        if request.path.startswith("/api/"):
            return JsonResponse({"error": "Not authenticated."}, status=401)

        next_url = request.get_full_path()
        return HttpResponseRedirect(f"{settings.LOGIN_URL}?{urlencode({'next': next_url})}")

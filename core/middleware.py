"""Headers that limit what a page may load, as a second line of defence."""
from django.conf import settings

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    # Charts set bar heights with style attributes. Inter comes from Google Fonts.
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data: blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


def security_headers(get_response):
    def middleware(request):
        response = get_response(request)
        # Django's error page for developers needs its own inline script.
        if not (settings.DEBUG and response.status_code >= 500):
            response.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        # Only our own pages may use the camera (for check-in).
        response.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        return response

    return middleware

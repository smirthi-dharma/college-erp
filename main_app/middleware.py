from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden


def build_csp(directives):
    return '; '.join('%s %s' % (name, ' '.join(values)) for name, values in directives.items())


class SecurityHeadersMiddleware:
    """Adds Content-Security-Policy (from settings.CSP_DIRECTIVES) and Permissions-Policy to every response."""

    PERMISSIONS_POLICY = 'camera=(), microphone=(), geolocation=(), payment=(), usb=()'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        header = 'Content-Security-Policy-Report-Only' if settings.CSP_REPORT_ONLY else 'Content-Security-Policy'
        response.headers.setdefault(header, build_csp(settings.CSP_DIRECTIVES))
        response.headers.setdefault('Permissions-Policy', self.PERMISSIONS_POLICY)
        return response


class LoginCheckMiddleWare:
    """Deny by default: a view must declare ``allowed_roles`` (see access.py) or be marked public.

    The decorators do the actual login/role checks; this middleware guarantees no
    endpoint can be added without choosing a policy.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        module = getattr(view_func, '__module__', '') or ''
        if module.startswith(('django.contrib.admin', 'django.contrib.auth.views', 'django.views.static')):
            return None  # Django's own views carry their own checks (is_staff, login_required, ...)
        if getattr(view_func, 'platform_admin_view', False):
            return None  # the platform admin's own pages: admin_view checks staff, listed e-mail and the authenticator code
        if getattr(view_func, 'is_public', False) or getattr(view_func, 'allowed_roles', None):
            return None
        return HttpResponseForbidden('Access policy missing for this page.')


class PausedCollegeMiddleware:
    """A paused college (College.is_active False) answers 503 on every page (docs/ONBOARDING_ACCEPTANCE.md, N5).

    Signature-checked webhooks still reach their views, so a payment or a delivery report is never lost; the platform admin
    stays reachable so the college can be resumed.
    """
    STILL_OPEN = ('/webhooks/whatsapp/', '/fees/razorpay/webhook/', '/static/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant = getattr(request, 'tenant', None)
        if tenant is not None and not getattr(tenant, 'is_active', True) and not self._open(request.path):
            from django.template.loader import render_to_string
            return HttpResponse(render_to_string('main_app/paused.html', {'college': tenant}), status=503)
        return self.get_response(request)

    @staticmethod
    def _open(path):
        return path.startswith(PausedCollegeMiddleware.STILL_OPEN + ('/' + settings.ADMIN_URL,))

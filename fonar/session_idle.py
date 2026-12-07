"""Sliding idle timeout shared by member, dashboard and Django Admin sessions."""
import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST

KEY = '_fonar_last_activity'


def login_url(request):
    if request.path.startswith('/admin/'):
        return reverse('admin:login')
    if request.path.startswith('/dashboard/'):
        return reverse('dashboard:admin-login')
    return reverse('login')


class IdleSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        now = time.time()
        limit = settings.SESSION_IDLE_TIMEOUT
        public_asset = (request.path.startswith(('/static/', '/media/', '/pwa/'))
                        or request.path in ('/sw.js', '/manifest.webmanifest'))
        status_request = request.path == '/session/status/'
        authenticated = request.user.is_authenticated
        if authenticated and not public_asset:
            last = request.session.get(KEY)
            if isinstance(last, (int, float)) and now - last > limit:
                target = login_url(request)
                logout(request)
                if request.path.startswith('/session/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    response = JsonResponse({'expired': True}, status=401)
                else:
                    response = redirect(target + '?expired=1')
                add_never_cache_headers(response)
                return response
            if not status_request:
                request.session[KEY] = now
                request.session.set_expiry(limit)
        response = self.get_response(request)
        # Initialize on successful login too, including existing sessions which
        # were established before this deployment.
        if request.user.is_authenticated and not public_asset:
            if KEY not in request.session:
                request.session[KEY] = now
                request.session.set_expiry(limit)
            add_never_cache_headers(response)
        return response


@ensure_csrf_cookie
@require_http_methods(['GET', 'POST'])
def session_status(request):
    if not request.user.is_authenticated:
        response = JsonResponse({'expired': True}, status=401)
    else:
        remaining = max(0, settings.SESSION_IDLE_TIMEOUT - (time.time() - request.session.get(KEY, time.time())))
        response = JsonResponse({'remaining': remaining})
    add_never_cache_headers(response)
    return response


@require_POST
def session_activity(request):
    return session_status(request)

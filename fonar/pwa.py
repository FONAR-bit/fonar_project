"""Public installation assets. Never store authenticated responses offline."""
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET


@require_GET
def manifest(request):
    response = JsonResponse({
        'id': '/', 'name': 'FONAR · Fondo Familiar de Ahorro', 'short_name': 'FONAR',
        'description': 'Tu espacio personal en el Fondo Familiar de Ahorro.',
        'lang': 'es', 'start_url': reverse('inicio'), 'scope': '/', 'display': 'standalone',
        'background_color': '#ffffff', 'theme_color': '#15334b',
        'prefer_related_applications': False,
        'icons': [{'src': reverse('pwa_icon', args=[size]), 'sizes': f'{size}x{size}',
                   'type': 'image/png', 'purpose': 'any'} for size in (192, 512)],
    }, content_type='application/manifest+json')
    response['Cache-Control'] = 'public, max-age=3600'
    return response


@require_GET
def icon(request, size):
    if size not in (180, 192, 512):
        from django.http import Http404
        raise Http404
    data = (Path(settings.BASE_DIR) / 'static' / 'pwa' / f'icon-{size}.png').read_bytes()
    response = HttpResponse(data, content_type='image/png')
    response['Cache-Control'] = 'public, max-age=86400'
    return response


@require_GET
def service_worker(request):
    response = HttpResponse((Path(settings.BASE_DIR) / 'static' / 'pwa' / 'sw.js').read_text(),
                            content_type='application/javascript')
    response['Cache-Control'] = 'no-cache'
    response['Service-Worker-Allowed'] = '/'
    return response

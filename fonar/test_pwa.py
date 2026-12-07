from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from PIL import Image


class InstallationTests(TestCase):
    def test_public_manifest_has_stable_identity_and_standalone_icons(self):
        response = self.client.get(reverse('pwa_manifest'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        data = response.json()
        self.assertEqual(data['id'], '/')
        self.assertEqual(data['scope'], '/')
        self.assertEqual(data['start_url'], reverse('inicio'))
        self.assertEqual(data['display'], 'standalone')
        self.assertEqual({i['sizes'] for i in data['icons']}, {'192x192', '512x512'})
        for icon in data['icons']:
            image = self.client.get(icon['src'])
            self.assertEqual(image.status_code, 200)
            self.assertEqual(Image.open(BytesIO(image.content)).size, tuple(map(int, icon['sizes'].split('x'))))
        self.assertEqual(self.client.get(reverse('pwa_icon', args=[180])).status_code, 200)
        self.assertEqual(self.client.get(reverse('pwa_icon', args=[999])).status_code, 404)

    def test_worker_network_only_and_no_caching_of_account_pages(self):
        response = self.client.get(reverse('pwa_worker'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Service-Worker-Allowed'], '/')
        self.assertEqual(response['Cache-Control'], 'no-cache')
        source = response.content.decode()
        self.assertIn("cache: 'no-store'", source)
        self.assertIn("event.request.method !== 'GET'", source)
        self.assertIn("event.request.mode !== 'navigate'", source)
        self.assertIn('Estás sin conexión', source)
        self.assertNotIn('caches.open', source)
        self.assertNotIn('cache.put', source)
        self.assertEqual(self.client.post(reverse('pwa_worker')).status_code, 405)

    def test_login_exposes_installation_without_bypassing_authentication(self):
        response = self.client.get(reverse('login'))
        self.assertContains(response, 'rel="manifest"')
        self.assertContains(response, 'apple-touch-icon')
        self.assertContains(response, 'serviceWorker.register')
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 302)
        self.assertEqual(self.client.get(reverse('presupuesto:inicio')).status_code, 302)

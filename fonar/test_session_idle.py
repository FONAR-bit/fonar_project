import time
from unittest.mock import patch

from django.contrib.auth import get_user_model, SESSION_KEY
from django.test import TestCase, Client
from django.urls import reverse

from .session_idle import KEY


class IdleTimeoutTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='idle_socio', password='prueba')
        self.admin = get_user_model().objects.create_superuser(username='idle_admin', password='prueba', email='idle@example.com')

    def stamp(self, value):
        session = self.client.session
        session[KEY] = value
        session.save()

    def test_600_seconds_is_allowed_but_more_than_600_logs_out(self):
        self.client.force_login(self.user)
        self.stamp(1000)
        with patch('fonar.session_idle.time.time', return_value=1600):
            self.assertEqual(self.client.get(reverse('session_status')).status_code, 200)
        with patch('fonar.session_idle.time.time', return_value=1600.1):
            self.assertEqual(self.client.get(reverse('session_status')).status_code, 401)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_polling_does_not_refresh_activity_but_interaction_does(self):
        self.client.force_login(self.user)
        self.stamp(1000)
        with patch('fonar.session_idle.time.time', return_value=1200):
            self.assertEqual(self.client.get(reverse('session_status')).json()['remaining'], 400)
        self.assertEqual(self.client.session[KEY], 1000)
        with patch('fonar.session_idle.time.time', return_value=1500):
            self.assertEqual(self.client.post(reverse('session_activity')).status_code, 200)
        self.assertEqual(self.client.session[KEY], 1500)
        with patch('fonar.session_idle.time.time', return_value=1700):
            self.assertEqual(self.client.get(reverse('session_status')).status_code, 200)
        self.assertEqual(self.client.session[KEY], 1500)

    def test_expired_forms_cannot_save_and_admin_redirects_match_interface(self):
        for user, path, login in [(self.user, reverse('presupuesto:concepto_nuevo'), reverse('login')),
                                 (self.admin, reverse('dashboard:home'), reverse('dashboard:admin-login')),
                                 (self.admin, reverse('admin:index'), reverse('admin:login'))]:
            self.client.force_login(user)
            self.stamp(time.time()-601)
            response = self.client.post(path, {'nombre':'No guardar', 'tipo':'gasto', 'activo':'on'})
            self.assertRedirects(response, login+'?expired=1', fetch_redirect_response=False)
            self.assertNotIn(SESSION_KEY, self.client.session)
        from presupuesto.models import Concepto
        self.assertFalse(Concepto.objects.filter(nombre='No guardar').exists())

    def test_activity_requires_csrf_and_cannot_revive_expired_session(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('session_activity')).status_code,403)
        self.client.force_login(self.user)
        self.stamp(time.time()-601)
        self.assertEqual(self.client.post(reverse('session_activity')).status_code,401)
        self.assertNotIn(SESSION_KEY,self.client.session)

    def test_active_navigation_renews_and_financial_responses_are_not_cached(self):
        self.client.force_login(self.user)
        self.stamp(time.time()-500)
        response = self.client.get(reverse('inicio'))
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response['Cache-Control'])
        self.assertGreater(self.client.session[KEY],time.time()-10)
        self.assertEqual(self.client.session.get_expiry_age(),600)
        self.assertContains(response,'js/session-idle.js')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response,'js/session-idle.js')

    def test_anonymous_status_and_existing_session_initialization(self):
        self.assertEqual(self.client.get(reverse('session_status')).status_code,401)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('session_status')).status_code,200)
        self.assertIn(KEY,self.client.session)
        self.assertEqual(self.client.get('/manifest.webmanifest').status_code,200)

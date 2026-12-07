from datetime import date
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from .models import Concepto, Deuda, Movimiento, PresupuestoMensual
from .services import resumen


class PresupuestoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uno = get_user_model().objects.create_user(username='socio_uno', password='prueba')
        cls.dos = get_user_model().objects.create_user(username='socio_dos', password='prueba')
        cls.admin = get_user_model().objects.create_superuser(username='admin_test', password='prueba', email='test@example.com')
        cls.ingreso = Concepto.objects.create(usuario=cls.uno, nombre='Salario privado', tipo='ingreso')
        cls.gasto = Concepto.objects.create(usuario=cls.uno, nombre='Vivienda privada', tipo='gasto')
        cls.ahorro = Concepto.objects.create(usuario=cls.uno, nombre='Meta privada', tipo='ahorro')
        cls.ajeno = Concepto.objects.create(usuario=cls.dos, nombre='Concepto ajeno', tipo='gasto')
        cls.deuda = Deuda.objects.create(usuario=cls.uno, nombre='Deuda privada', fecha_inicial=date(2026, 1, 1), saldo_inicial=1000)
        cls.deuda_ajena = Deuda.objects.create(usuario=cls.dos, nombre='Deuda ajena', fecha_inicial=date(2026, 1, 1), saldo_inicial=2000)

    def setUp(self):
        self.client.force_login(self.uno)

    def movement_data(self, **changes):
        data = {'fecha': '2026-06-15', 'concepto': self.gasto.pk, 'monto': '110', 'moneda': 'COP',
                'tasa_cambio': '1', 'descuentos': '0', 'capital': '0', 'intereses': '0', 'nota': ''}
        data.update(changes)
        return data

    def test_empty_start_and_no_admin_registration(self):
        response = self.client.get(reverse('presupuesto:inicio'))
        self.assertContains(response, 'Mi presupuesto')
        self.assertEqual(Movimiento.objects.count(), 0)
        for model in [Concepto, Deuda, Movimiento, PresupuestoMensual]:
            self.assertNotIn(model, admin.site._registry)

    def test_anonymous_redirected(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('presupuesto:inicio')).status_code, 302)

    def test_admin_cannot_read_or_write_any_route(self):
        self.client.force_login(self.admin)
        routes = [('inicio', []), ('concepto_nuevo', []), ('concepto_editar', [self.ingreso.pk]),
                  ('planificar', []), ('deuda_nueva', []), ('deuda_editar', [self.deuda.pk]),
                  ('movimiento_nuevo', []), ('movimiento_editar', [999]), ('eliminar', ['deuda', self.deuda.pk])]
        for name, args in routes:
            for method in ['get', 'post']:
                with self.subTest(name=name, method=method):
                    self.assertEqual(getattr(self.client, method)(reverse('presupuesto:'+name, args=args)).status_code, 403)

    def test_third_party_cannot_read_or_write_any_route_or_see_menu(self):
        tercero = get_user_model().objects.create_user(username='tercero_test', tipo_usuario='tercero')
        # La comprobación se realiza en cada petición, incluso si cambia el tipo
        # de una cuenta que ya tenía presupuesto.
        concepto = Concepto.objects.create(usuario=tercero, nombre='Historial tercero', tipo='gasto')
        deuda = Deuda.objects.create(usuario=tercero, nombre='Deuda tercero', fecha_inicial=date(2026, 1, 1), saldo_inicial=1000)
        mov = Movimiento.objects.create(concepto=concepto, fecha=date(2026, 6, 1), monto=20)
        plan = PresupuestoMensual.objects.create(concepto=concepto, anio=2026, mes=6, monto=100)
        self.client.force_login(tercero)
        routes = [('inicio', []), ('concepto_nuevo', []), ('concepto_editar', [concepto.pk]),
                  ('planificar', []), ('deuda_nueva', []), ('deuda_editar', [deuda.pk]),
                  ('movimiento_nuevo', []), ('movimiento_editar', [mov.pk])]
        routes += [('eliminar', [tipo, obj.pk]) for tipo, obj in
                   [('concepto', concepto), ('deuda', deuda), ('movimiento', mov), ('presupuesto', plan)]]
        for name, args in routes:
            for method in ['get', 'post']:
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(reverse('presupuesto:'+name, args=args))
                    self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.client.get(reverse('inicio')), 'Mi presupuesto')
        self.assertTrue(Movimiento.objects.filter(pk=mov.pk).exists())
        self.client.force_login(self.uno)
        self.assertContains(self.client.get(reverse('inicio')), 'Mi presupuesto')

    def test_all_admin_flags_block_access(self):
        for flag in ['is_staff', 'is_admin', 'is_superuser']:
            user = get_user_model().objects.create_user(username='flag_'+flag, **{flag: True})
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('presupuesto:inicio')).status_code, 403)

    def test_other_user_cannot_get_edit_delete_records(self):
        mov = Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=20)
        plan = PresupuestoMensual.objects.create(concepto=self.gasto, anio=2026, mes=6, monto=200)
        self.client.force_login(self.dos)
        routes = [('concepto_editar', [self.gasto.pk]), ('deuda_editar', [self.deuda.pk]),
                  ('movimiento_editar', [mov.pk]), ('eliminar', ['concepto', self.gasto.pk]),
                  ('eliminar', ['deuda', self.deuda.pk]), ('eliminar', ['movimiento', mov.pk]),
                  ('eliminar', ['presupuesto', plan.pk])]
        for name, args in routes:
            for method in ['get', 'post']:
                with self.subTest(name=name, method=method):
                    self.assertEqual(getattr(self.client, method)(reverse('presupuesto:'+name, args=args)).status_code, 404)
        self.assertTrue(Movimiento.objects.filter(pk=mov.pk).exists())
        response = self.client.get(reverse('presupuesto:inicio'), {'anio': 2026, 'mes': 0})
        for name in ['Vivienda privada', 'Salario privado', 'Deuda privada']:
            self.assertNotContains(response, name)

    def test_forged_foreign_keys_rejected(self):
        url = reverse('presupuesto:movimiento_nuevo')
        for changes in [{'concepto': self.ajeno.pk}, {'deuda': self.deuda_ajena.pk, 'capital': 100, 'intereses': 10}]:
            response = self.client.post(url, self.movement_data(**changes))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        response = self.client.post(reverse('presupuesto:planificar'), {'concepto': self.ajeno.pk, 'anio': 2026, 'mes': 6, 'monto': 99})
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Movimiento.objects.count(), 0)
        self.assertEqual(PresupuestoMensual.objects.count(), 0)

    def test_posted_user_is_ignored(self):
        self.client.post(reverse('presupuesto:concepto_nuevo'), {'nombre': 'Propio', 'tipo': 'gasto', 'activo': 'on', 'usuario': self.dos.pk})
        self.assertEqual(Concepto.objects.get(nombre='Propio').usuario, self.uno)

    def test_budget_repeat_update_zero_and_year_separation(self):
        url = reverse('presupuesto:planificar')
        data = {'concepto': self.gasto.pk, 'anio': 2026, 'mes': 6, 'monto': '200', 'repetir': 'on'}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(PresupuestoMensual.objects.count(), 7)
        data.update(monto='0', repetir='')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(PresupuestoMensual.objects.get(mes=6).monto, 0)
        self.assertEqual(PresupuestoMensual.objects.get(mes=7).monto, 200)
        data.update(anio=2027, monto=50)
        self.client.post(url, data)
        self.assertEqual(resumen(self.uno, 2026, 0)['previsto_salida'], 1200)
        self.assertEqual(resumen(self.uno, 2027, 0)['previsto_salida'], 50)

    def test_multiple_transactions_count_budget_only_once(self):
        PresupuestoMensual.objects.create(concepto=self.gasto, anio=2026, mes=6, monto=100)
        for amount in [30, 40]:
            Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=amount)
        data = resumen(self.uno, 2026, 6)
        self.assertEqual(data['previsto_salida'], 100)
        self.assertEqual(data['salidas'], 70)
        self.assertEqual(data['diferencia_salidas'], 30)

    def test_currency_savings_tax_and_period_totals(self):
        impuesto = Concepto.objects.create(usuario=self.uno, nombre='Retención', tipo='impuesto')
        Movimiento.objects.create(concepto=self.ingreso, fecha=date(2026, 6, 1), monto=Decimal('100'), moneda='USD', descuentos=Decimal('2.50'), tasa_cambio=Decimal('4000.123456'))
        for concept, amount in [(self.gasto, 200000), (self.ahorro, 50000), (impuesto, 10000)]:
            Movimiento.objects.create(concepto=concept, fecha=date(2026, 6, 1), monto=amount)
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2025, 6, 1), monto=999)
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 7, 1), monto=20)
        Movimiento.objects.create(concepto=self.ajeno, fecha=date(2026, 6, 1), monto=888)
        data = resumen(self.uno, 2026, 6)
        self.assertEqual(data['totales']['ingreso'], Decimal('390012.04'))
        self.assertEqual(data['salidas'], 260000)
        self.assertEqual(data['disponible'], Decimal('130012.04'))
        self.assertEqual(resumen(self.uno, 2026, 0)['salidas'], 260020)

    def test_debt_payment_edit_delete_and_no_double_count(self):
        url = reverse('presupuesto:movimiento_nuevo')
        data = self.movement_data(deuda=self.deuda.pk, capital='100', intereses='10')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        mov = Movimiento.objects.get()
        self.assertEqual(Deuda.objects.get(pk=self.deuda.pk).saldo, 900)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 110)
        data.update(monto='210', capital='200')
        self.assertEqual(self.client.post(reverse('presupuesto:movimiento_editar', args=[mov.pk]), data).status_code, 302)
        self.assertEqual(Deuda.objects.get(pk=self.deuda.pk).saldo, 800)
        self.client.post(reverse('presupuesto:eliminar', args=['movimiento', mov.pk]))
        self.assertEqual(Deuda.objects.get(pk=self.deuda.pk).saldo, 1000)

    def test_invalid_money_debt_and_dates(self):
        cases = [{'monto': '-1'}, {'tasa_cambio': '0', 'moneda': 'USD'}, {'descuentos': '111'},
                 {'concepto': self.ingreso.pk, 'descuentos': '111'},
                 {'deuda': self.deuda.pk, 'capital': '1001', 'intereses': '0', 'monto': '1001'},
                 {'deuda': self.deuda.pk, 'capital': '99', 'intereses': '10'},
                 {'deuda': self.deuda.pk, 'moneda': 'USD', 'capital': '100', 'intereses': '10'},
                 {'deuda': self.deuda.pk, 'fecha': '2025-12-31', 'capital': '100', 'intereses': '10'},
                 {'capital': '1'}, {'descuentos': '1'}, {'concepto': 'invalid'}]
        for changes in cases:
            with self.subTest(changes=changes):
                response = self.client.post(reverse('presupuesto:movimiento_nuevo'), self.movement_data(**changes))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
        self.assertEqual(Movimiento.objects.count(), 0)

    def test_debt_cannot_be_reduced_below_paid_or_moved_after_payment(self):
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=110, deuda=self.deuda, capital=100, intereses=10)
        for changes in [{'saldo_inicial': '50'}, {'fecha_inicial': '2026-07-01'}, {'saldo_inicial': ''}]:
            data = {'nombre': 'Deuda privada', 'fecha_inicial': '2026-01-01', 'saldo_inicial': '1000', **changes}
            response = self.client.post(reverse('presupuesto:deuda_editar', args=[self.deuda.pk]), data)
            self.assertTrue(response.context['form'].errors)

    def test_used_category_type_cannot_change_and_protected_delete(self):
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=20)
        response = self.client.post(reverse('presupuesto:concepto_editar', args=[self.gasto.pk]), {'nombre': self.gasto.nombre, 'tipo': 'ingreso', 'activo': 'on'})
        self.assertTrue(response.context['form'].errors)
        self.client.post(reverse('presupuesto:eliminar', args=['concepto', self.gasto.pk]))
        self.assertTrue(Concepto.objects.filter(pk=self.gasto.pk).exists())

    def test_inactive_concept_keeps_history_but_rejects_new_records(self):
        mov = Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=20)
        self.gasto.activo = False
        self.gasto.save()
        response = self.client.post(reverse('presupuesto:movimiento_nuevo'), self.movement_data())
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 20)
        response = self.client.post(reverse('presupuesto:movimiento_editar', args=[mov.pk]), self.movement_data(monto=30))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 30)

    def test_cumulative_debt_payments_cannot_exceed_initial_balance(self):
        url = reverse('presupuesto:movimiento_nuevo')
        data = self.movement_data(monto=610, deuda=self.deuda.pk, capital=600, intereses=10)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        response = self.client.post(url, data)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Movimiento.objects.count(), 1)
        self.assertEqual(Deuda.objects.get(pk=self.deuda.pk).saldo, 400)

    def test_get_does_not_delete_and_csrf_is_required(self):
        url = reverse('presupuesto:eliminar', args=['deuda', self.deuda.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(Deuda.objects.filter(pk=self.deuda.pk).exists())
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.uno)
        self.assertEqual(client.post(url).status_code, 403)

    def test_no_cache_and_pagination_and_forms_render(self):
        Movimiento.objects.bulk_create([Movimiento(concepto=self.gasto, fecha=date(2026, 6, 1), monto=1) for _ in range(21)])
        response = self.client.get(reverse('presupuesto:inicio'), {'anio': 2026, 'mes': 6})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(len(response.context['pagina']), 20)
        self.assertContains(response, 'Siguiente')
        response = self.client.get(reverse('presupuesto:inicio'), {'anio': 'invalid', 'mes': 13})
        self.assertEqual(response.status_code, 200)
        for route in ['concepto_nuevo', 'planificar', 'deuda_nueva', 'movimiento_nuevo']:
            self.assertContains(self.client.get(reverse('presupuesto:'+route)), 'Guardar')

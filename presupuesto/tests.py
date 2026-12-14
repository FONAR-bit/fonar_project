from datetime import date
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from .models import Concepto, Deuda, Movimiento, PresupuestoMensual, EjecucionMensual, DetalleConcepto, TipoConcepto
from .services import resumen, analisis_deuda


class PresupuestoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uno = get_user_model().objects.create_user(username='socio_uno', password='prueba')
        cls.dos = get_user_model().objects.create_user(username='socio_dos', password='prueba')
        cls.admin = get_user_model().objects.create_superuser(username='admin_test', password='prueba', email='test@example.com')
        cls.detalle_deuda = DetalleConcepto.objects.create(usuario=cls.uno, nombre='Créditos bancarios', suma_deuda=True)
        cls.ingreso = Concepto.objects.create(usuario=cls.uno, nombre='Salario privado', tipo='ingreso')
        cls.gasto = Concepto.objects.create(usuario=cls.uno, nombre='Vivienda privada', tipo='gasto', detalle=cls.detalle_deuda)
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
        for model in [Concepto, Deuda, Movimiento, PresupuestoMensual, EjecucionMensual, DetalleConcepto, TipoConcepto]:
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
        data = {'concepto': self.gasto.pk, 'anio': 2026, 'mes': 6, 'monto': '200', 'moneda': 'COP', 'repetir': 'on'}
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

    def test_no_cache_and_monthly_table_and_forms_render(self):
        Movimiento.objects.bulk_create([Movimiento(concepto=self.gasto, fecha=date(2026, 6, 1), monto=1) for _ in range(21)])
        response = self.client.get(reverse('presupuesto:inicio'), {'anio': 2026, 'mes': 6})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(len(response.context['tabla_mes']), 3)
        self.assertEqual(response.context['salidas'], 21)
        self.assertContains(response, 'Guardar mes')
        self.assertNotContains(response, 'Registrar movimiento')
        response = self.client.get(reverse('presupuesto:inicio'), {'anio': 'invalid', 'mes': 13})
        self.assertEqual(response.status_code, 200)
        for route in ['concepto_nuevo', 'planificar', 'deuda_nueva', 'movimiento_nuevo']:
            self.assertContains(self.client.get(reverse('presupuesto:'+route)), 'Guardar')

    def month_payload(self, anio=2026, mes=6):
        url = reverse('presupuesto:inicio') + f'?anio={anio}&mes={mes}'
        response = self.client.get(url)
        data = {'revision': response.context['revision']}
        for row in response.context['tabla_mes']:
            if row['bloqueada']:
                continue
            for field in row['form']:
                value = field.value()
                data[field.html_name] = '' if value is None else str(value)
        return url, data

    def test_monthly_active_concepts_owner_and_previous_values(self):
        self.ahorro.activo = False
        self.ahorro.save()
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=30)
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 2), monto=40)
        PresupuestoMensual.objects.create(concepto=self.gasto, anio=2026, mes=6, monto=100)
        url, data = self.month_payload()
        self.assertEqual(Decimal(data[f'c{self.gasto.pk}-monto']), 70)
        self.assertNotIn(f'c{self.ahorro.pk}-monto', data)
        self.assertNotIn(f'c{self.ajeno.pk}-monto', data)
        data[f'c{self.gasto.pk}-monto'] = '80'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Movimiento.objects.count(), 2)  # Historial conservado.
        self.assertEqual(EjecucionMensual.objects.count(), 1)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 80)
        self.assertEqual(resumen(self.uno, 2026, 6)['diferencia_salidas'], 20)
        url, data = self.month_payload()
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(EjecucionMensual.objects.count(), 1)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 80)

    def test_monthly_replaces_and_clears_without_duplicating(self):
        url, data = self.month_payload()
        data[f'c{self.gasto.pk}-monto'] = '150'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        url, data = self.month_payload()
        data[f'c{self.gasto.pk}-monto'] = '250'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(EjecucionMensual.objects.get().monto, 250)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 250)
        self.assertEqual(resumen(self.uno, 2026, 7)['salidas'], 0)
        self.assertEqual(resumen(self.uno, 2025, 6)['salidas'], 0)
        url, data = self.month_payload()
        data[f'c{self.gasto.pk}-monto'] = ''
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(EjecucionMensual.objects.get().monto, 0)

    def test_monthly_usd_and_atomic_validation(self):
        url, data = self.month_payload()
        prefix = f'c{self.ingreso.pk}-'
        data.update({prefix+'monto':'100', prefix+'moneda':'USD', prefix+'tasa_cambio':'4000.123456', prefix+'descuentos':'2.5'})
        data[f'c{self.gasto.pk}-monto'] = '-10'
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(EjecucionMensual.objects.count(), 0)
        data[f'c{self.gasto.pk}-monto'] = '10'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 6)['totales']['ingreso'], Decimal('390012.04'))
        self.assertEqual(resumen(self.uno, 2026, 0)['salidas'], 10)

    def test_monthly_manual_balance_and_capital_do_not_change_cash_totals(self):
        url, data = self.month_payload()
        prefix = f'c{self.gasto.pk}-'
        data.update({prefix+'monto':'600000', prefix+'capital':'200000',
                     prefix+'intereses':'50000', prefix+'saldo_deuda':'12000000'})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        info = resumen(self.uno, 2026, 6)
        self.assertEqual(info['deuda_total'], 12000000)
        self.assertEqual(info['deuda_periodo'], '06/2026')
        self.assertEqual(info['salidas'], 600000)
        url, data = self.month_payload()
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(EjecucionMensual.objects.count(), 1)
        url, data = self.month_payload(mes=7)
        data.update({prefix+'monto':'500000', prefix+'saldo_deuda':'11000000'})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 6)['deuda_total'], 11000000)
        self.assertEqual(resumen(self.uno, 2026, 6)['deuda_periodo'], '07/2026')
        self.assertEqual(resumen(self.uno, 2026, 0)['deuda_total'], 11000000)
        self.assertEqual(EjecucionMensual.objects.get(mes=6).saldo_deuda, 12000000)

    def test_monthly_balances_sum_only_latest_snapshot_and_cross_year(self):
        other = Concepto.objects.create(usuario=self.uno, nombre='Otro banco', tipo='gasto', detalle=self.detalle_deuda)
        EjecucionMensual.objects.create(concepto=self.gasto, anio=2026, mes=12, saldo_deuda=1000)
        EjecucionMensual.objects.create(concepto=other, anio=2026, mes=12, saldo_deuda=2000)
        self.assertEqual(resumen(self.uno, 2026, 0)['deuda_total'], 3000)
        EjecucionMensual.objects.create(concepto=self.gasto, anio=2027, mes=1, saldo_deuda=900)
        EjecucionMensual.objects.create(concepto=other, anio=2027, mes=1, saldo_deuda=1800)
        EjecucionMensual.objects.create(concepto=self.ingreso, anio=2027, mes=2, monto=5000)
        EjecucionMensual.objects.create(concepto=self.ajeno, anio=2030, mes=12, saldo_deuda=99999)
        info = resumen(self.uno, 2026, 6)
        self.assertEqual(info['deuda_total'], 2700)
        self.assertEqual(info['deuda_periodo'], '01/2027')
        # Cambiar un saldo anterior no reemplaza el mes más reciente.
        EjecucionMensual.objects.filter(concepto=self.gasto, anio=2026).update(saldo_deuda=8000)
        self.assertEqual(resumen(self.uno, 2027, 1)['deuda_total'], 2700)

    def test_monthly_forged_ids_missing_rows_stale_data_and_permissions(self):
        url, data = self.month_payload()
        url, data = self.month_payload()
        del data[f'c{self.gasto.pk}-presente']
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(EjecucionMensual.objects.count(), 0)
        url, data = self.month_payload()
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=50)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 50)
        self.client.force_login(self.dos)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        tercero = get_user_model().objects.create_user(username='tercero_mensual', tipo_usuario='tercero')
        for user in [self.admin, tercero]:
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_monthly_zero_plan_annual_readonly_and_inactive_history(self):
        url, data = self.month_payload()
        data[f'c{self.gasto.pk}-monto'] = '25'
        self.client.post(url, data)
        self.gasto.activo = False
        self.gasto.save()
        response = self.client.get(url)
        self.assertEqual(response.context['salidas'], 25)
        self.assertContains(response, f'name="c{self.gasto.pk}-monto"')
        annual = reverse('presupuesto:inicio')+'?anio=2026&mes=0'
        self.assertNotContains(self.client.get(annual), 'Guardar mes')
        self.assertEqual(self.client.post(annual, {}).status_code, 400)
        for query in ['?anio=bad&mes=6', '?anio=2026&mes=13']:
            self.assertEqual(self.client.post(reverse('presupuesto:inicio')+query, {}).status_code, 400)

    def test_monthly_zero_overrides_legacy_and_empty_month_creates_nothing(self):
        url, data = self.month_payload()
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(EjecucionMensual.objects.count(), 0)
        Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=50)
        url, data = self.month_payload()
        data[f'c{self.gasto.pk}-monto'] = ''
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 0)
        self.assertEqual(Movimiento.objects.count(), 1)
        self.assertEqual(EjecucionMensual.objects.count(), 1)

    def test_monthly_legacy_multiple_debts_consolidate_without_deleting_history(self):
        another = Deuda.objects.create(usuario=self.uno, nombre='Otro banco', fecha_inicial=date(2026, 1, 1), saldo_inicial=2000)
        for d in [self.deuda, another]:
            Movimiento.objects.create(concepto=self.gasto, fecha=date(2026, 6, 1), monto=110, deuda=d, capital=100, intereses=10)
        url, data = self.month_payload()
        self.assertEqual(Decimal(data[f'c{self.gasto.pk}-monto']), 220)
        data[f'c{self.gasto.pk}-saldo_deuda'] = '2500'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Movimiento.objects.count(), 2)
        self.assertEqual(resumen(self.uno, 2026, 6)['salidas'], 220)
        self.assertEqual(resumen(self.uno, 2026, 6)['deuda_total'], 2500)

    def test_budget_usd_conversion_repetition_and_execution_rate(self):
        payload = {'concepto': self.ingreso.pk, 'anio':2026, 'mes':6, 'monto':'100',
                   'moneda':'USD', 'tasa_cambio':'4000', 'repetir':'on'}
        self.assertEqual(self.client.post(reverse('presupuesto:planificar'), payload).status_code, 302)
        self.assertEqual(PresupuestoMensual.objects.count(), 7)
        plan = PresupuestoMensual.objects.get(mes=6)
        self.assertEqual(plan.moneda, 'USD')
        self.assertEqual(plan.monto, 100)
        self.assertEqual(plan.valor_cop, 400000)
        initial_table = self.client.get(reverse('presupuesto:inicio')+'?anio=2026&mes=6')
        initial_row = next(f for f in initial_table.context['tabla_mes'] if f['concepto'].pk == self.ingreso.pk)
        self.assertEqual(initial_row['form']['moneda'].value(), 'USD')
        self.assertEqual(initial_row['form']['tasa_cambio'].value(), 4000)
        self.assertEqual(resumen(self.uno, 2026, 0)['previsto_ingreso'], 2800000)
        url, data = self.month_payload()
        prefix = f'c{self.ingreso.pk}-'
        data.update({prefix+'moneda':'USD', prefix+'monto':'100', prefix+'tasa_cambio':'4100'})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        info = resumen(self.uno, 2026, 6)
        fila = next(f for f in info['filas'] if f['concepto'].pk == self.ingreso.pk)
        self.assertEqual(fila['previsto'], 400000)
        self.assertEqual(fila['real'], 410000)
        self.assertEqual(fila['diferencia'], -10000)

    def test_budget_trm_validation_cop_compatibility_and_edit(self):
        url = reverse('presupuesto:planificar')
        data = {'concepto':self.gasto.pk, 'anio':2026, 'mes':6, 'monto':'100', 'moneda':'USD'}
        for rate in ['', '0', '-4000', 'invalid']:
            data['tasa_cambio'] = rate
            response = self.client.post(url, data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        self.assertEqual(PresupuestoMensual.objects.count(), 0)
        data.update(moneda='COP', tasa_cambio='')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        plan = PresupuestoMensual.objects.get()
        self.assertEqual(plan.tasa_cambio, 1)
        self.assertEqual(plan.valor_cop, 100)
        edit = reverse('presupuesto:plan_editar', args=[plan.pk])
        response = self.client.get(edit)
        self.assertEqual(response.context['form']['moneda'].value(), 'COP')
        data.update(moneda='USD', tasa_cambio='4000.123456', monto='100')
        self.assertEqual(self.client.post(edit, data).status_code, 302)
        plan.refresh_from_db()
        self.assertEqual(plan.valor_cop, Decimal('400012.35'))
        self.assertEqual(PresupuestoMensual.objects.count(), 1)

    def test_configuration_pages_are_separate_private_and_scoped(self):
        plan = PresupuestoMensual.objects.create(concepto=self.gasto, anio=2026, mes=6, monto=100)
        for name, expected in [('conceptos',self.gasto.nombre), ('planes',self.gasto.nombre)]:
            url = reverse('presupuesto:'+name)+'?anio=2026&mes=6'
            self.assertContains(self.client.get(url), expected)
            self.client.force_login(self.dos)
            self.assertNotContains(self.client.get(url), expected)
            self.client.force_login(self.admin)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.client.force_login(self.uno)
        main = self.client.get(reverse('presupuesto:inicio'))
        self.assertNotContains(main, 'id="deudas"')
        self.assertNotContains(main, 'id="conceptos"')
        self.client.force_login(self.dos)
        edit = reverse('presupuesto:plan_editar', args=[plan.pk])
        self.assertEqual(self.client.get(edit).status_code, 404)
        self.assertEqual(self.client.post(edit, {}).status_code, 404)
        tercero = get_user_model().objects.create_user(username='tercero_config', tipo_usuario='tercero')
        self.client.force_login(tercero)
        for name in ['conceptos', 'deudas', 'planes']:
            self.assertEqual(self.client.get(reverse('presupuesto:'+name)).status_code, 403)
        self.assertEqual(self.client.get(edit).status_code, 403)

    def test_monthly_trm_is_visible_once_and_rejects_missing_usd_rate(self):
        url, data = self.month_payload()
        response = self.client.get(url)
        self.assertContains(response, '<th>TRM COP/USD</th>', html=True)
        self.assertContains(response, f'name="c{self.ingreso.pk}-tasa_cambio"', count=1)
        prefix = f'c{self.ingreso.pk}-'
        data.update({prefix+'monto':'3000',prefix+'moneda':'USD',prefix+'tasa_cambio':''})
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        self.assertEqual(EjecucionMensual.objects.count(), 0)
        data[prefix+'tasa_cambio'] = '4000'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 6)['totales']['ingreso'], 12000000)

    def test_manual_balance_blank_zero_and_invalid_values(self):
        url, data = self.month_payload()
        prefix = f'c{self.gasto.pk}-'
        data[prefix+'saldo_deuda'] = '1000'
        self.assertEqual(self.client.post(url,data).status_code, 302)
        url, data = self.month_payload(mes=7)
        data[prefix+'saldo_deuda'] = '0'
        self.assertEqual(self.client.post(url,data).status_code, 302)
        info = resumen(self.uno, 2026, 7)
        self.assertEqual(info['deuda_total'], 0)
        self.assertEqual(info['deuda_periodo'], '07/2026')
        url, data = self.month_payload(mes=7)
        data[prefix+'saldo_deuda'] = ''
        self.assertEqual(self.client.post(url,data).status_code, 302)
        self.assertEqual(resumen(self.uno, 2026, 7)['deuda_total'], 1000)
        self.assertEqual(resumen(self.uno, 2026, 7)['deuda_periodo'], '06/2026')
        url, data = self.month_payload()
        data[prefix+'saldo_deuda'] = '-1'
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        url, data = self.month_payload()
        data[f'c{self.ingreso.pk}-saldo_deuda'] = '100'
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        self.assertEqual(resumen(self.uno, 2026, 6)['deuda_total'], 1000)

    def test_manual_balances_precarga_and_retired_debt_page(self):
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,saldo_deuda=850000)
        url, data = self.month_payload()
        self.assertEqual(Decimal(data[f'c{self.gasto.pk}-saldo_deuda']),850000)
        response = self.client.get(url)
        self.assertNotContains(response, '>Deudas</a>')
        self.assertNotContains(response, 'Deuda asociada')
        self.assertContains(response, 'Saldos declarados de 06/2026')
        self.assertRedirects(self.client.get(reverse('presupuesto:deudas')),reverse('presupuesto:inicio'))

    def test_difference_colors_follow_income_and_expense_direction(self):
        from html.parser import HTMLParser
        class Colors(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tipo = None
                self.colors = {}
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'tr' and 'data-tipo' in attrs:
                    self.tipo = attrs['data-tipo']
                if tag == 'td' and 'data-diferencia' in attrs:
                    self.colors[self.tipo] = attrs.get('class', '')
        for real_gasto, real_ingreso, gasto_color, ingreso_color in [(80,120,'text-success','text-success'),(120,80,'text-danger','text-danger'),(100,100,'text-secondary','text-secondary')]:
            for c, real in [(self.gasto,real_gasto),(self.ingreso,real_ingreso)]:
                PresupuestoMensual.objects.update_or_create(concepto=c,anio=2026,mes=6,defaults={'monto':100})
                EjecucionMensual.objects.update_or_create(concepto=c,anio=2026,mes=6,defaults={'monto':real})
            page = self.client.get(reverse('presupuesto:inicio')+'?anio=2026&mes=6')
            parser = Colors()
            parser.feed(page.content.decode())
            self.assertIn(gasto_color,parser.colors['gasto'])
            self.assertIn(ingreso_color,parser.colors['ingreso'])

    def test_detalle_crud_owner_duplicates_and_protected_delete(self):
        url = reverse('presupuesto:detalle_nuevo')
        payload = {'nombre':'Servicios públicos', 'suma_deuda':'', 'usuario':self.dos.pk}
        self.assertEqual(self.client.post(url,payload).status_code,302)
        detalle = DetalleConcepto.objects.get(nombre='Servicios públicos')
        self.assertEqual(detalle.usuario,self.uno)
        self.assertFalse(detalle.suma_deuda)
        response = self.client.post(url,payload)
        self.assertTrue(response.context['form'].errors)
        # El mismo nombre sí puede existir para otro socio.
        self.client.force_login(self.dos)
        self.assertEqual(self.client.post(url,payload).status_code,302)
        edit = reverse('presupuesto:detalle_editar',args=[detalle.pk])
        self.assertEqual(self.client.get(edit).status_code,404)
        self.assertEqual(self.client.post(edit,payload).status_code,404)
        self.assertEqual(self.client.post(reverse('presupuesto:eliminar',args=['detalle',detalle.pk])).status_code,404)
        self.client.force_login(self.uno)
        self.gasto.detalle = detalle
        self.gasto.save()
        self.client.post(reverse('presupuesto:eliminar',args=['detalle',detalle.pk]))
        self.assertTrue(DetalleConcepto.objects.filter(pk=detalle.pk).exists())
        self.assertEqual(self.client.post(edit,{'nombre':'Servicios públicos','suma_deuda':'on'}).status_code,302)
        detalle.refresh_from_db()
        self.assertTrue(detalle.suma_deuda)

    def test_concepto_accepts_only_own_detalle(self):
        ajeno = DetalleConcepto.objects.create(usuario=self.dos,nombre='Categoría secreta',suma_deuda=True)
        url = reverse('presupuesto:concepto_editar',args=[self.gasto.pk])
        data = {'nombre':self.gasto.nombre,'tipo':'gasto','activo':'on','detalle':ajeno.pk}
        response = self.client.post(url,data)
        self.assertTrue(response.context['form'].errors)
        self.assertNotContains(self.client.get(url),'Categoría secreta')
        self.gasto.refresh_from_db()
        self.assertEqual(self.gasto.detalle,self.detalle_deuda)
        data['detalle'] = self.detalle_deuda.pk
        self.assertEqual(self.client.post(url,data).status_code,302)

    def test_only_marked_categories_count_in_latest_debt_and_history(self):
        no_deuda = DetalleConcepto.objects.create(usuario=self.uno,nombre='Servicios',suma_deuda=False)
        servicio = Concepto.objects.create(usuario=self.uno,nombre='Luz',tipo='gasto',detalle=no_deuda)
        sin_detalle = Concepto.objects.create(usuario=self.uno,nombre='Otro gasto',tipo='gasto')
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,saldo_deuda=1000)
        EjecucionMensual.objects.create(concepto=servicio,anio=2026,mes=7,saldo_deuda=500)
        EjecucionMensual.objects.create(concepto=sin_detalle,anio=2026,mes=8,saldo_deuda=9999)
        info = resumen(self.uno,2026,6)
        self.assertEqual(info['deuda_total'],1000)
        self.assertEqual(info['deuda_periodo'],'06/2026')
        self.assertEqual(analisis_deuda(self.uno,2026,7)['informados'],0)
        no_deuda.suma_deuda = True
        no_deuda.save()
        self.assertEqual(resumen(self.uno,2026,0)['deuda_total'],500)
        self.assertEqual(analisis_deuda(self.uno,2026,7)['total'],500)
        no_deuda.suma_deuda = False
        no_deuda.save()
        self.assertEqual(resumen(self.uno,2026,0)['deuda_total'],1000)

    def test_kpi_concept_filter_and_partial_month_save(self):
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,monto=100)
        PresupuestoMensual.objects.create(concepto=self.ingreso,anio=2026,mes=6,monto=200)
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,monto=80,saldo_deuda=1000)
        EjecucionMensual.objects.create(concepto=self.ingreso,anio=2026,mes=6,monto=220)
        url = reverse('presupuesto:inicio')+f'?anio=2026&mes=6&concepto={self.gasto.pk}'
        response = self.client.get(url)
        self.assertEqual(response.context['salidas'],80)
        self.assertEqual(response.context['previsto_salida'],100)
        self.assertEqual(response.context['diferencia_salidas'],20)
        self.assertEqual(response.context['totales']['ingreso'],0)
        self.assertEqual(len(response.context['tabla_mes']),1)
        form = response.context['tabla_mes'][0]['form']
        data = {field.html_name: '' if field.value() is None else str(field.value()) for field in form}
        data['revision'] = response.context['revision']
        data[f'c{self.gasto.pk}-monto'] = '90'
        saved = self.client.post(url,data)
        self.assertEqual(saved.status_code,302)
        self.assertIn(f'concepto={self.gasto.pk}',saved.url)
        self.assertEqual(EjecucionMensual.objects.get(concepto=self.ingreso).monto,220)
        self.assertEqual(resumen(self.uno,2026,6,self.gasto.pk)['salidas'],90)
        for identifier in [str(self.ajeno.pk),'bad','-1']:
            foreign = reverse('presupuesto:inicio')+f'?concepto={identifier}'
            self.assertEqual(self.client.get(foreign).status_code,404)
            self.assertEqual(self.client.post(foreign,{}).status_code,404)

    def test_debt_analysis_month_movement_year_boundary_missing_and_zero(self):
        for year,month,saldo in [(2026,12,1200),(2027,1,1000),(2027,3,0)]:
            EjecucionMensual.objects.create(concepto=self.gasto,anio=year,mes=month,saldo_deuda=saldo)
        info = analisis_deuda(self.uno,2027,1)
        self.assertEqual(info['total'],1000)
        self.assertEqual(info['filas'][0]['anterior'],1200)
        self.assertEqual(info['filas'][0]['cambio'],-200)
        self.assertIsNone(info['evolucion'][1]['total'])
        self.assertEqual(info['evolucion'][2]['total'],0)
        self.assertEqual(analisis_deuda(self.uno,2027,0)['mes'],3)
        url = reverse('presupuesto:inicio')+f'?anio=2027&mes=1&concepto={self.gasto.pk}'
        response = self.client.get(url)
        self.assertIn('anio=2026&mes=12',response.context['deuda_prev'])
        self.assertIn(f'concepto={self.gasto.pk}',response.context['deuda_next'])
        self.assertEqual(response.context['analisis_deuda']['total'],1000)
        self.assertEqual(response.context['deuda_total'],0)  # La última foto es marzo.
        self.assertContains(response,'Deuda de capital por concepto')

    def test_new_category_routes_block_admin_third_party_and_anonymous(self):
        routes = [('detalles',[]),('detalle_nuevo',[]),('detalle_editar',[self.detalle_deuda.pk]),
                  ('eliminar',['detalle',self.detalle_deuda.pk])]
        tercero = get_user_model().objects.create_user(username='tercero_detalles',tipo_usuario='tercero')
        for user in [self.admin,tercero]:
            self.client.force_login(user)
            for name,args in routes:
                for method in ['get','post']:
                    self.assertEqual(getattr(self.client,method)(reverse('presupuesto:'+name,args=args)).status_code,403)
        self.client.logout()
        for name,args in routes:
            self.assertEqual(self.client.get(reverse('presupuesto:'+name,args=args)).status_code,302)

    def test_existing_balance_classification_migration_is_scoped_and_idempotent(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        old = Concepto.objects.create(usuario=self.uno,nombre='Crédito existente',tipo='gasto')
        EjecucionMensual.objects.create(concepto=old,anio=2026,mes=6,saldo_deuda=2000)
        EjecucionMensual.objects.create(concepto=self.ajeno,anio=2026,mes=6,saldo_deuda=3000)
        forward = import_module('presupuesto.migrations.0006_clasificar_saldos_existentes').clasificar_saldos
        forward(apps,SimpleNamespace(connection=connection))
        forward(apps,SimpleNamespace(connection=connection))
        old.refresh_from_db()
        self.ajeno.refresh_from_db()
        self.assertTrue(old.detalle.suma_deuda)
        self.assertEqual(old.detalle.usuario,self.uno)
        self.assertEqual(self.ajeno.detalle.usuario,self.dos)
        self.assertEqual(DetalleConcepto.objects.filter(usuario=self.uno,nombre='Deudas de capital').count(),1)
        self.assertEqual(resumen(self.uno,2026,6)['deuda_total'],2000)

    def plan_payload(self, anio=2026, mes=6):
        url = reverse('presupuesto:planes')+f'?anio={anio}&mes={mes}'
        response = self.client.get(url)
        data = {'revision':response.context['revision']}
        for row in response.context['filas_plan']:
            for field in row['form']:
                if field.name == 'seleccionar':
                    continue
                data[field.html_name] = '' if field.value() is None else str(field.value())
        return url,data

    def test_planning_grid_all_concepts_save_multiple_rows_idempotent(self):
        url,data = self.plan_payload()
        self.assertIn(f'p{self.gasto.pk}-monto',data)
        self.assertIn(f'p{self.ingreso.pk}-monto',data)
        self.assertNotIn(f'p{self.ajeno.pk}-monto',data)
        data.update({f'p{self.gasto.pk}-monto':'100',f'p{self.ingreso.pk}-monto':'200',
                     f'p{self.ingreso.pk}-moneda':'USD',f'p{self.ingreso.pk}-tasa_cambio':'4000'})
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(PresupuestoMensual.objects.count(),2)
        self.assertEqual(resumen(self.uno,2026,6)['previsto_ingreso'],800000)
        url,data = self.plan_payload()
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(PresupuestoMensual.objects.count(),2)
        self.assertEqual(resumen(self.uno,2026,6)['previsto_salida'],100)

    def test_planning_mass_copy_selected_only_with_old_months_and_actuals_preserved(self):
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=5,monto=50)
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2027,mes=1,monto=70)
        PresupuestoMensual.objects.create(concepto=self.ahorro,anio=2026,mes=7,monto=80)
        real = EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=7,monto=20,saldo_deuda=1000)
        url,data = self.plan_payload()
        data.update({f'p{self.gasto.pk}-monto':'300',f'p{self.gasto.pk}-seleccionar':'on',
                     f'p{self.ingreso.pk}-monto':'500','replicar':'on'})
        self.assertEqual(self.client.post(url,data).status_code,302)
        for month in range(6,13):
            self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,anio=2026,mes=month).monto,300)
        self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,mes=5).monto,50)
        self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,anio=2027).monto,70)
        self.assertEqual(PresupuestoMensual.objects.get(concepto=self.ahorro,mes=7).monto,80)
        self.assertEqual(PresupuestoMensual.objects.filter(concepto=self.ingreso).count(),1)
        real.refresh_from_db()
        self.assertEqual(real.monto,20)
        self.assertEqual(real.saldo_deuda,1000)

    def test_planning_copy_unchanged_values_and_december_stops_at_year(self):
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=11,monto=100)
        url,data = self.plan_payload(mes=11)
        data.update({f'p{self.gasto.pk}-seleccionar':'on','replicar':'on'})
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(PresupuestoMensual.objects.filter(concepto=self.gasto).count(),2)
        url,data = self.plan_payload(mes=12)
        data.update({f'p{self.gasto.pk}-monto':'200',f'p{self.gasto.pk}-seleccionar':'on','replicar':'on'})
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(PresupuestoMensual.objects.get(mes=12).monto,200)
        self.assertEqual(PresupuestoMensual.objects.filter(anio=2027).count(),0)

    def test_planning_historical_inactive_visible_entire_year_and_editable(self):
        self.gasto.activo=False
        self.gasto.save()
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,monto=100)
        url,data = self.plan_payload(mes=1)
        self.assertIn(f'p{self.gasto.pk}-monto',data)
        data[f'p{self.gasto.pk}-monto']='120'
        self.assertEqual(self.client.post(url,data).status_code,302)
        for month in [1,6,12]:
            response=self.client.get(reverse('presupuesto:planes')+f'?anio=2026&mes={month}')
            self.assertContains(response,self.gasto.nombre)
            response=self.client.get(reverse('presupuesto:inicio')+f'?anio=2026&mes={month}')
            self.assertContains(response,f'name="c{self.gasto.pk}-monto"')
        annual=self.client.get(reverse('presupuesto:planes')+'?anio=2026&mes=0')
        self.assertContains(annual,'Vista anual 2026')
        self.assertContains(annual,self.gasto.nombre)
        self.assertNotContains(self.client.get(reverse('presupuesto:planes')+'?anio=2027&mes=1'),self.gasto.nombre)

    def test_planning_protected_delete_for_actual_new_and_legacy_but_past_edits_allowed(self):
        for kind in ['monthly','legacy']:
            month=6 if kind=='monthly' else 5
            plan=PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=month,monto=100)
            if kind=='monthly':
                EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=month,monto=0)
            else:
                Movimiento.objects.create(concepto=self.gasto,fecha=date(2026,month,1),monto=10)
            delete=reverse('presupuesto:eliminar',args=['presupuesto',plan.pk])
            self.assertEqual(self.client.get(delete).status_code,302)
            self.assertEqual(self.client.post(delete).status_code,302)
            self.assertTrue(PresupuestoMensual.objects.filter(pk=plan.pk).exists())
            url,data=self.plan_payload(mes=month)
            self.assertContains(self.client.get(url),'Protegido: con reales')
            data[f'p{self.gasto.pk}-monto']='150'
            self.assertEqual(self.client.post(url,data).status_code,302)
            plan.refresh_from_db()
            self.assertEqual(plan.monto,150)
        disposable=PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=4,monto=100)
        self.client.post(reverse('presupuesto:eliminar',args=['presupuesto',disposable.pk]))
        self.assertFalse(PresupuestoMensual.objects.filter(pk=disposable.pk).exists())
        self.client.post(reverse('presupuesto:eliminar',args=['concepto',self.gasto.pk]))
        self.assertTrue(Concepto.objects.filter(pk=self.gasto.pk).exists())

    def test_planning_atomic_validation_stale_tabs_and_empty_copy(self):
        url,data=self.plan_payload()
        data[f'p{self.gasto.pk}-monto']='100'
        data[f'p{self.ingreso.pk}-monto']='-1'
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        self.assertEqual(PresupuestoMensual.objects.count(),0)
        url,data=self.plan_payload()
        data['replicar']='on'
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        data[f'p{self.gasto.pk}-seleccionar']='on'
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        self.assertEqual(PresupuestoMensual.objects.count(),0)
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=6,monto=200)
        self.assertEqual(self.client.post(url,data).status_code,409)
        url,data=self.plan_payload()
        data[f'p{self.gasto.pk}-monto']=''
        self.assertTrue(self.client.post(url,data).context['error_tabla'])
        self.assertEqual(PresupuestoMensual.objects.get().monto,200)

    def test_planning_bulk_privacy_and_invalid_periods(self):
        url,data=self.plan_payload()
        self.client.force_login(self.dos)
        self.assertEqual(self.client.post(url,data).status_code,409)
        self.assertEqual(PresupuestoMensual.objects.count(),0)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post(url,data).status_code,403)
        self.client.force_login(self.uno)
        for query in ['?anio=2026&mes=0','?anio=2026&mes=13','?anio=bad&mes=6']:
            self.assertEqual(self.client.post(reverse('presupuesto:planes')+query,{}).status_code,400)

    def test_annual_planning_totals_cop_usd_mixed_rates_and_year_scope(self):
        for month in range(1,13):
            PresupuestoMensual.objects.create(concepto=self.gasto,anio=2027,mes=month,monto=680000)
            PresupuestoMensual.objects.create(concepto=self.ingreso,anio=2027,mes=month,monto=4500,moneda='USD',tasa_cambio=3500)
        PresupuestoMensual.objects.create(concepto=self.ingreso,anio=2028,mes=1,monto=999999)
        PresupuestoMensual.objects.create(concepto=self.ajeno,anio=2027,mes=1,monto=999999)
        response=self.client.get(reverse('presupuesto:planes')+'?anio=2027&mes=0')
        rows={r['concepto'].pk:r for r in response.context['filas_plan']}
        self.assertEqual(rows[self.gasto.pk]['total_cop'],8160000)
        self.assertEqual(rows[self.ingreso.pk]['total_usd'],54000)
        self.assertEqual(rows[self.ingreso.pk]['total_cop'],189000000)
        self.assertFalse(rows[self.ahorro.pk]['tiene_plan'])
        self.assertContains(response,'Total</th>')
        PresupuestoMensual.objects.filter(concepto=self.ingreso,anio=2027,mes=1).update(tasa_cambio=4000)
        PresupuestoMensual.objects.filter(concepto=self.ingreso,anio=2027,mes=2).update(monto=1000,moneda='COP',tasa_cambio=1)
        response=self.client.get(reverse('presupuesto:planes')+'?anio=2027&mes=0')
        row=next(r for r in response.context['filas_plan'] if r['concepto'].pk==self.ingreso.pk)
        self.assertEqual(row['total_usd'],49500)
        self.assertEqual(row['total_cop'],175501000)

    def test_custom_types_direction_totals_and_debt(self):
        for nombre, naturaleza in [('Honorarios', 'ingreso'), ('Bancos', 'salida')]:
            self.assertEqual(self.client.post(reverse('presupuesto:tipo_nuevo'), {'nombre': nombre, 'naturaleza': naturaleza}).status_code, 302)
            tipo = TipoConcepto.objects.get(usuario=self.uno, nombre=nombre)
            self.assertEqual(self.client.post(reverse('presupuesto:concepto_nuevo'), {'nombre': nombre, 'tipo_personal': tipo.pk, 'detalle': self.detalle_deuda.pk, 'activo':'on'}).status_code, 302)
            c = Concepto.objects.get(usuario=self.uno, nombre=nombre)
            PresupuestoMensual.objects.create(concepto=c, anio=2027, mes=1, monto=100)
            e = EjecucionMensual(concepto=c, anio=2027, mes=1, monto=120 if naturaleza == 'ingreso' else 80,
                                 descuentos=10 if naturaleza == 'ingreso' else 0,
                                 saldo_deuda=500 if naturaleza == 'salida' else None)
            e.full_clean()
            e.save()
            self.assertEqual(c.get_tipo_display(), nombre)
        r = resumen(self.uno, 2027, 1)
        self.assertEqual(r['totales']['ingreso'], 110)
        self.assertEqual(r['salidas'], 80)
        self.assertEqual(r['disponible'], 30)
        self.assertEqual(r['deuda_total'], 500)
        self.assertEqual(analisis_deuda(self.uno, 2027, 1)['total'], 500)
        self.assertTrue(all(f['favorable'] for f in r['filas']))

    def test_custom_types_ownership_permissions_and_protected_delete(self):
        tipo = TipoConcepto.objects.create(usuario=self.dos, nombre='Privado', naturaleza='salida')
        for route, args in [('tipo_editar', [tipo.pk]), ('eliminar', ['tipo', tipo.pk])]:
            self.assertEqual(self.client.get(reverse('presupuesto:'+route,args=args)).status_code, 404)
            self.assertEqual(self.client.post(reverse('presupuesto:'+route,args=args), {}).status_code, 404)
        response = self.client.post(reverse('presupuesto:concepto_nuevo'), {'nombre':'No permitido', 'tipo_personal':tipo.pk, 'activo':'on'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Concepto.objects.filter(nombre='No permitido').exists())
        own = TipoConcepto.objects.create(usuario=self.uno, nombre='Propio', naturaleza='salida')
        self.gasto.tipo_personal = own
        self.gasto.save()
        self.client.post(reverse('presupuesto:eliminar',args=['tipo', own.pk]))
        self.assertTrue(TipoConcepto.objects.filter(pk=own.pk).exists())
        for user in [self.admin, get_user_model().objects.create_user(username='externo_tipo',tipo_usuario='tercero')]:
            self.client.force_login(user)
            for route, args in [('tipos', []), ('tipo_nuevo', []), ('tipo_editar', [own.pk])]:
                self.assertEqual(self.client.get(reverse('presupuesto:'+route,args=args)).status_code,403)

    def test_custom_type_rename_preserves_selection_and_history(self):
        tipo = TipoConcepto.objects.create(usuario=self.uno,nombre='Gasto',naturaleza='salida')
        self.gasto.tipo_personal = tipo
        self.gasto.save()
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2027,mes=1,monto=90)
        url = reverse('presupuesto:tipo_editar',args=[tipo.pk])
        self.assertEqual(self.client.post(url, {'nombre':'Familia','naturaleza':'salida'}).status_code,302)
        self.client.get(reverse('presupuesto:concepto_editar',args=[self.gasto.pk]))
        self.assertFalse(TipoConcepto.objects.filter(usuario=self.uno,nombre='Gasto').exists())
        self.gasto.refresh_from_db()
        self.assertEqual(self.gasto.get_tipo_display(),'Familia')
        response = self.client.post(url, {'nombre':'Familia','naturaleza':'ingreso'})
        self.assertEqual(response.status_code,200)
        tipo.refresh_from_db()
        self.assertEqual(tipo.naturaleza,'salida')

    def test_type_migration_preserves_legacy_totals_and_owners(self):
        from importlib import import_module
        from django.apps import apps
        migration = import_module('presupuesto.migrations.0008_tipos_existentes')
        before = resumen(self.uno,2027,1)
        migration.migrar(apps,None)
        migration.migrar(apps,None)
        for c in Concepto.objects.all():
            self.assertEqual(c.tipo_personal.usuario_id,c.usuario_id)
            self.assertEqual(c.tipo_calculo,c.tipo)
        self.assertEqual(TipoConcepto.objects.filter(usuario=self.uno).count(),4)
        self.assertEqual(resumen(self.uno,2027,1)['disponible'],before['disponible'])

    def test_available_budget_uses_plans_in_cop_and_respects_period_and_owner(self):
        PresupuestoMensual.objects.create(concepto=self.ingreso, anio=2027, mes=1,
            monto=4000, moneda='USD', tasa_cambio=3725)
        PresupuestoMensual.objects.create(concepto=self.gasto, anio=2027, mes=1, monto=13000000)
        PresupuestoMensual.objects.create(concepto=self.ahorro, anio=2027, mes=1, monto=609000)
        PresupuestoMensual.objects.create(concepto=self.gasto, anio=2027, mes=2, monto=20000000)
        PresupuestoMensual.objects.create(concepto=self.ajeno, anio=2027, mes=1, monto=999999)
        url = reverse('presupuesto:inicio')
        response = self.client.get(url, {'anio':2027, 'mes':1})
        self.assertEqual(response.context['disponible_presupuestado'], Decimal('1291000'))
        self.assertEqual(response.context['disponible'], 0)
        self.assertContains(response, 'Disponible según presupuesto:')
        self.assertEqual(resumen(self.uno,2027,1,self.gasto.pk)['disponible_presupuestado'], -13000000)
        self.assertEqual(resumen(self.uno,2027,2)['disponible_presupuestado'], -20000000)
        self.assertEqual(resumen(self.uno,2027,3)['disponible_presupuestado'], 0)
        self.assertEqual(resumen(self.uno,2027,0)['disponible_presupuestado'], -18709000)

    def test_annual_evolution_compares_actual_and_planned_by_month(self):
        custom = TipoConcepto.objects.create(usuario=self.uno, nombre='Honorarios', naturaleza='ingreso')
        self.ingreso.tipo_personal = custom
        self.ingreso.save()
        self.ahorro.activo = False
        self.ahorro.save()
        for concept, month, amount, currency, rate in [
            (self.ingreso,1,4000,'USD',3725), (self.gasto,1,13000000,'COP',1),
            (self.ahorro,1,609000,'COP',1), (self.gasto,2,100,'USD',4000),
            (self.ajeno,1,99999999,'COP',1)]:
            PresupuestoMensual.objects.create(concepto=concept,anio=2027,mes=month,monto=amount,moneda=currency,tasa_cambio=rate)
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2028,mes=1,monto=99999999)
        EjecucionMensual.objects.create(concepto=self.ingreso,anio=2027,mes=1,monto=4000,moneda='USD',tasa_cambio=3700,descuentos=100)
        EjecucionMensual.objects.create(concepto=self.gasto,anio=2027,mes=1,monto=14000000)
        EjecucionMensual.objects.create(concepto=self.ahorro,anio=2027,mes=1,monto=500000)
        # The monthly total replaces this legacy record rather than adding twice.
        Movimiento.objects.create(concepto=self.gasto,fecha=date(2027,1,5),monto=777)
        response = self.client.get(reverse('presupuesto:inicio'),{'anio':2027,'mes':0})
        rows = response.context['mensual']
        self.assertEqual(len(rows),12)
        jan, feb, march = rows[:3]
        self.assertEqual(jan['ingresos'],14430000)
        self.assertEqual(jan['salidas'],14500000)
        self.assertEqual(jan['diferencia_real'],-70000)
        self.assertEqual(jan['ingresos_estimados'],14900000)
        self.assertEqual(jan['salidas_estimadas'],13609000)
        self.assertEqual(jan['diferencia_estimada'],1291000)
        self.assertEqual(feb['diferencia_estimada'],-400000)
        self.assertEqual(march['diferencia_real'],0)
        self.assertEqual(march['diferencia_estimada'],0)
        self.assertEqual(sum(r['diferencia_estimada'] for r in rows),response.context['disponible_presupuestado'])
        self.assertEqual(sum(r['diferencia_real'] for r in rows),response.context['disponible'])
        self.assertContains(response,'Diferencia real COP')
        self.assertContains(response,'Diferencia estimada COP')
        filtered = resumen(self.uno,2027,0,self.gasto.pk)['mensual'][0]
        self.assertEqual(filtered['ingresos_estimados'],0)
        self.assertEqual(filtered['salidas_estimadas'],13000000)
        self.assertEqual(filtered['diferencia_real'],-14000000)

    def test_copy_budget_to_selected_past_future_and_different_year(self):
        source = PresupuestoMensual.objects.create(concepto=self.ingreso,anio=2027,mes=6,monto=4000,moneda='USD',tasa_cambio=3700)
        for year, month in [(2027,2),(2027,10),(2026,12),(2028,1)]:
            PresupuestoMensual.objects.update_or_create(concepto=self.gasto,anio=year,mes=month,defaults={'monto':99})
            url,data = self.plan_payload(2027,6)
            data.update({'accion':'copiar_destino','anio_destino':year,'mes_destino':month,'confirmar_copia':'on',
                         f'p{self.ingreso.pk}-seleccionar':'on',f'p{self.ingreso.pk}-monto':'4500',
                         f'p{self.gasto.pk}-monto':'12345','replicar':'on'})
            response=self.client.post(url,data)
            self.assertRedirects(response,reverse('presupuesto:planes')+f'?anio={year}&mes={month}',fetch_redirect_response=False)
            target=PresupuestoMensual.objects.get(concepto=self.ingreso,anio=year,mes=month)
            self.assertEqual((target.monto,target.moneda,target.tasa_cambio),(4500,'USD',3700))
            self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,anio=year,mes=month).monto,99)
            self.assertFalse(PresupuestoMensual.objects.filter(concepto=self.gasto,anio=2027,mes=6).exists())
        source.refresh_from_db()
        self.assertEqual(source.monto,4000)
        self.assertEqual(PresupuestoMensual.objects.filter(concepto=self.ingreso,anio=2027).count(),3)

    def test_copy_budget_replaces_plan_preserves_actuals_and_inactive_history(self):
        self.gasto.activo=False
        self.gasto.save()
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2027,mes=6,monto=250)
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2026,mes=2,monto=100)
        actual=EjecucionMensual.objects.create(concepto=self.gasto,anio=2026,mes=2,monto=80,saldo_deuda=1000)
        legacy=Movimiento.objects.create(concepto=self.gasto,fecha=date(2026,2,3),monto=40)
        url,data=self.plan_payload(2027,6)
        data.update({'accion':'copiar_destino','anio_destino':2026,'mes_destino':2,'confirmar_copia':'on',
                     f'p{self.gasto.pk}-seleccionar':'on',f'p{self.gasto.pk}-monto':'0'})
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,anio=2026,mes=2).monto,0)
        self.assertEqual(PresupuestoMensual.objects.get(concepto=self.gasto,anio=2027).monto,250)
        actual.refresh_from_db();legacy.refresh_from_db()
        self.assertEqual((actual.monto,actual.saldo_deuda,legacy.monto),(80,1000,40))
        target=self.client.get(reverse('presupuesto:planes'),{'anio':2026,'mes':2})
        self.assertContains(target,self.gasto.nombre)

    def test_copy_budget_invalid_destination_or_confirmation_is_atomic(self):
        for year,month,confirm,select in [(2027,6,True,True),(1999,1,True,True),
                (2101,1,True,True),(2027,13,True,True),('',1,True,True),
                (2027,'',True,True),(2027,2,False,True),(2027,2,True,False)]:
            url,data=self.plan_payload(2027,6)
            data.update({'accion':'copiar_destino','anio_destino':year,'mes_destino':month,
                         f'p{self.ingreso.pk}-monto':'100'})
            if confirm:data['confirmar_copia']='on'
            if select:data[f'p{self.ingreso.pk}-seleccionar']='on'
            response=self.client.post(url,data)
            self.assertEqual(response.status_code,200)
            self.assertFalse(PresupuestoMensual.objects.exists())
        url,data=self.plan_payload(2027,6)
        data.update({'accion':'copiar_destino','anio_destino':2027,'mes_destino':2,'confirmar_copia':'on',
                     f'p{self.ingreso.pk}-seleccionar':'on'})
        self.assertEqual(self.client.post(url,data).status_code,200)
        self.assertFalse(PresupuestoMensual.objects.exists())

    def test_copy_budget_rejects_stale_state_and_foreign_rows(self):
        url,data=self.plan_payload(2027,6)
        data.update({'accion':'copiar_destino','anio_destino':2027,'mes_destino':2,'confirmar_copia':'on',
                     f'p{self.ingreso.pk}-seleccionar':'on',f'p{self.ingreso.pk}-monto':'100'})
        PresupuestoMensual.objects.create(concepto=self.gasto,anio=2027,mes=2,monto=55)
        self.assertEqual(self.client.post(url,data).status_code,409)
        self.assertFalse(PresupuestoMensual.objects.filter(concepto=self.ingreso).exists())
        url,data=self.plan_payload(2027,6)
        data.update({'accion':'copiar_destino','anio_destino':2027,'mes_destino':2,'confirmar_copia':'on',
                     f'p{self.ajeno.pk}-seleccionar':'on',f'p{self.ajeno.pk}-monto':'100',
                     f'p{self.ajeno.pk}-moneda':'COP',f'p{self.ajeno.pk}-tasa_cambio':'1'})
        self.assertEqual(self.client.post(url,data).status_code,200)
        self.assertFalse(PresupuestoMensual.objects.filter(concepto=self.ajeno).exists())

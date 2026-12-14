from decimal import Decimal
from django.db.models import Q

from .models import Concepto, Movimiento, PresupuestoMensual, EjecucionMensual


def conceptos_del_anio(usuario, anio):
    return Concepto.objects.filter(usuario=usuario).filter(
        Q(activo=True)
        | Q(pk__in=PresupuestoMensual.objects.filter(anio=anio).values('concepto_id'))
        | Q(pk__in=EjecucionMensual.objects.filter(anio=anio).values('concepto_id'))
        | Q(pk__in=Movimiento.objects.filter(fecha__year=anio).values('concepto_id'))
    ).select_related('detalle', 'tipo_personal')


def tiene_reales(concepto, anio, mes):
    return (EjecucionMensual.objects.filter(concepto=concepto, anio=anio, mes=mes).exists()
            or Movimiento.objects.filter(concepto=concepto, fecha__year=anio, fecha__month=mes).exists())


def movimientos_efectivos(usuario, anio=None, mes=None):
    """El total mensual tiene prioridad sobre el registro anterior del mismo período."""
    mensual = EjecucionMensual.objects.filter(concepto__usuario=usuario).select_related('concepto__tipo_personal', 'deuda')
    anterior = Movimiento.objects.filter(concepto__usuario=usuario).select_related('concepto__tipo_personal', 'deuda')
    if anio:
        mensual, anterior = mensual.filter(anio=anio), anterior.filter(fecha__year=anio)
    if mes:
        mensual, anterior = mensual.filter(mes=mes), anterior.filter(fecha__month=mes)
    mensual = list(mensual)
    keys = {(m.concepto_id, m.anio, m.mes) for m in mensual}
    return sorted(mensual + [m for m in anterior if (m.concepto_id, m.fecha.year, m.fecha.month) not in keys],
                  key=lambda m: (m.fecha, m.pk or 0), reverse=True)


def resumen(usuario, anio, mes, concepto_id=None):
    conceptos_qs = conceptos_del_anio(usuario, anio)
    previstos = PresupuestoMensual.objects.filter(concepto__usuario=usuario, anio=anio).select_related('concepto__tipo_personal')
    movimientos = movimientos_efectivos(usuario, anio, mes)
    if concepto_id:
        conceptos_qs = conceptos_qs.filter(pk=concepto_id)
        previstos = previstos.filter(concepto_id=concepto_id)
        movimientos = [m for m in movimientos if m.concepto_id == concepto_id]
    conceptos = list(conceptos_qs)
    if mes:
        previstos = previstos.filter(mes=mes)
    plan = {}
    detalle_plan = {}
    real = {}
    monthly = {i: {'mes': i, 'ingresos': Decimal('0'), 'salidas': Decimal('0'),
                   'ingresos_estimados': Decimal('0'), 'salidas_estimadas': Decimal('0')}
               for i in range(1, 13)}
    for p in previstos:
        plan[p.concepto_id] = plan.get(p.concepto_id, Decimal('0')) + p.valor_cop
        detalle_plan[p.concepto_id] = p if mes else None
        key = 'ingresos_estimados' if p.concepto.tipo_calculo == 'ingreso' else 'salidas_estimadas'
        monthly[p.mes][key] += p.valor_cop
    for m in movimientos:
        real[m.concepto_id] = real.get(m.concepto_id, Decimal('0')) + m.valor_cop
        key = 'ingresos' if m.concepto.tipo_calculo == 'ingreso' else 'salidas'
        monthly[m.fecha.month][key] += m.valor_cop
    for values in monthly.values():
        values['diferencia_real'] = values['ingresos'] - values['salidas']
        values['diferencia_estimada'] = values['ingresos_estimados'] - values['salidas_estimadas']
    rows = []
    totals = {tipo: Decimal('0') for tipo, _ in Concepto.TIPOS}
    previsto_ingreso = previsto_salida = Decimal('0')
    for c in conceptos:
        p, r = plan.get(c.pk, Decimal('0')), real.get(c.pk, Decimal('0'))
        favorable = r >= p if c.tipo_calculo == 'ingreso' else r <= p
        rows.append({'concepto': c, 'previsto': p, 'plan_original': detalle_plan.get(c.pk), 'real': r, 'diferencia': p-r, 'favorable': favorable,
                     'porcentaje': min(100, max(0, int(r/p*100))) if p else (100 if r else 0)})
        totals[c.tipo_calculo] += r
        if c.tipo_calculo == 'ingreso':
            previsto_ingreso += p
        else:
            previsto_salida += p
    salidas = totals['gasto'] + totals['ahorro'] + totals['impuesto']
    declarados = EjecucionMensual.objects.filter(concepto__usuario=usuario, concepto__detalle__suma_deuda=True, saldo_deuda__isnull=False)
    declarados = declarados.filter(Q(concepto__tipo_personal__naturaleza='salida') | Q(concepto__tipo_personal__isnull=True, concepto__tipo='gasto'))
    if concepto_id:
        declarados = declarados.filter(concepto_id=concepto_id)
    ultimo = declarados.order_by('-anio', '-mes').first()
    deuda_total = sum((m.saldo_deuda for m in declarados.filter(anio=ultimo.anio, mes=ultimo.mes)), Decimal('0')) if ultimo else Decimal('0')
    return {'filas': rows, 'movimientos': movimientos, 'totales': totals, 'salidas': salidas,
            'disponible': totals['ingreso']-salidas, 'disponible_presupuestado': previsto_ingreso-previsto_salida,
            'previsto_ingreso': previsto_ingreso,
            'diferencia_ingresos': previsto_ingreso-totals['ingreso'],
            'previsto_salida': previsto_salida, 'diferencia_salidas': previsto_salida-salidas,
            'deuda_total': deuda_total,
            'deuda_periodo': f'{ultimo.mes:02d}/{ultimo.anio}' if ultimo else None,
            'mensual': list(monthly.values())}


def analisis_deuda(usuario, anio, mes, concepto_id=None):
    """Fotos mensuales: no arrastra saldos ausentes ni suma meses diferentes."""
    conceptos = Concepto.objects.filter(usuario=usuario, detalle__suma_deuda=True).select_related('detalle', 'tipo_personal')
    conceptos = conceptos.filter(Q(tipo_personal__naturaleza='salida') | Q(tipo_personal__isnull=True, tipo='gasto'))
    if concepto_id:
        conceptos = conceptos.filter(pk=concepto_id)
    conceptos = list(conceptos)
    datos = list(EjecucionMensual.objects.filter(concepto__in=conceptos, anio__in=[anio-1, anio]).select_related('concepto'))
    informados = [m for m in datos if m.anio == anio and m.saldo_deuda is not None]
    elegido = mes or max((m.mes for m in informados), default=12)
    anterior_anio, anterior_mes = (anio, elegido-1) if elegido > 1 else (anio-1, 12)
    mapa = {(m.concepto_id, m.anio, m.mes): m.saldo_deuda for m in datos}
    filas = []
    for c in conceptos:
        saldo = mapa.get((c.pk, anio, elegido))
        previo = mapa.get((c.pk, anterior_anio, anterior_mes))
        filas.append({'concepto': c, 'saldo': saldo, 'anterior': previo,
                      'cambio': saldo-previo if saldo is not None and previo is not None else None})
    maximo = max((f['saldo'] for f in filas if f['saldo'] is not None), default=Decimal('0'))
    for f in filas:
        f['barra'] = int(f['saldo']/maximo*100) if f['saldo'] is not None and maximo else 0
    evolucion = []
    for numero in range(1, 13):
        valores = [mapa.get((c.pk, anio, numero)) for c in conceptos]
        presentes = [v for v in valores if v is not None]
        evolucion.append({'mes': numero, 'total': sum(presentes, Decimal('0')) if presentes else None,
                          'informados': len(presentes), 'conceptos': len(conceptos)})
    return {'filas': filas, 'total': sum((f['saldo'] for f in filas if f['saldo'] is not None), Decimal('0')),
            'informados': sum(f['saldo'] is not None for f in filas), 'conceptos': len(conceptos),
            'mes': elegido, 'anio': anio, 'anterior': f'{anterior_mes:02d}/{anterior_anio}', 'evolucion': evolucion}

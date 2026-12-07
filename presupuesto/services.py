from decimal import Decimal

from .models import Concepto, Deuda, Movimiento, PresupuestoMensual, EjecucionMensual


def movimientos_efectivos(usuario, anio=None, mes=None):
    """El total mensual tiene prioridad sobre el registro anterior del mismo período."""
    mensual = EjecucionMensual.objects.filter(concepto__usuario=usuario).select_related('concepto', 'deuda')
    anterior = Movimiento.objects.filter(concepto__usuario=usuario).select_related('concepto', 'deuda')
    if anio:
        mensual, anterior = mensual.filter(anio=anio), anterior.filter(fecha__year=anio)
    if mes:
        mensual, anterior = mensual.filter(mes=mes), anterior.filter(fecha__month=mes)
    mensual = list(mensual)
    keys = {(m.concepto_id, m.anio, m.mes) for m in mensual}
    return sorted(mensual + [m for m in anterior if (m.concepto_id, m.fecha.year, m.fecha.month) not in keys],
                  key=lambda m: (m.fecha, m.pk or 0), reverse=True)


def resumen(usuario, anio, mes):
    conceptos = list(Concepto.objects.filter(usuario=usuario))
    previstos = PresupuestoMensual.objects.filter(concepto__usuario=usuario, anio=anio)
    movimientos = movimientos_efectivos(usuario, anio, mes)
    if mes:
        previstos = previstos.filter(mes=mes)
    plan = {}
    detalle_plan = {}
    real = {}
    for p in previstos:
        plan[p.concepto_id] = plan.get(p.concepto_id, Decimal('0')) + p.valor_cop
        detalle_plan[p.concepto_id] = p if mes else None
    monthly = {i: {'mes': i, 'ingresos': Decimal('0'), 'salidas': Decimal('0')} for i in range(1, 13)}
    for m in movimientos:
        real[m.concepto_id] = real.get(m.concepto_id, Decimal('0')) + m.valor_cop
        key = 'ingresos' if m.concepto.tipo == 'ingreso' else 'salidas'
        monthly[m.fecha.month][key] += m.valor_cop
    rows = []
    totals = {tipo: Decimal('0') for tipo, _ in Concepto.TIPOS}
    previsto_ingreso = previsto_salida = Decimal('0')
    for c in conceptos:
        p, r = plan.get(c.pk, Decimal('0')), real.get(c.pk, Decimal('0'))
        favorable = r >= p if c.tipo == 'ingreso' else r <= p
        rows.append({'concepto': c, 'previsto': p, 'plan_original': detalle_plan.get(c.pk), 'real': r, 'diferencia': p-r, 'favorable': favorable,
                     'porcentaje': min(100, max(0, int(r/p*100))) if p else (100 if r else 0)})
        totals[c.tipo] += r
        if c.tipo == 'ingreso':
            previsto_ingreso += p
        else:
            previsto_salida += p
    salidas = totals['gasto'] + totals['ahorro'] + totals['impuesto']
    declarados = EjecucionMensual.objects.filter(concepto__usuario=usuario, concepto__tipo='gasto', saldo_deuda__isnull=False)
    ultimo = declarados.order_by('-anio', '-mes').first()
    deuda_total = sum((m.saldo_deuda for m in declarados.filter(anio=ultimo.anio, mes=ultimo.mes)), Decimal('0')) if ultimo else Decimal('0')
    return {'filas': rows, 'movimientos': movimientos, 'totales': totals, 'salidas': salidas,
            'disponible': totals['ingreso']-salidas, 'previsto_ingreso': previsto_ingreso,
            'previsto_salida': previsto_salida, 'diferencia_salidas': previsto_salida-salidas,
            'deuda_total': deuda_total,
            'deuda_periodo': f'{ultimo.mes:02d}/{ultimo.anio}' if ultimo else None,
            'mensual': list(monthly.values())}

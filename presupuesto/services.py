from decimal import Decimal

from .models import Concepto, Deuda, Movimiento, PresupuestoMensual


def resumen(usuario, anio, mes):
    conceptos = list(Concepto.objects.filter(usuario=usuario))
    previstos = PresupuestoMensual.objects.filter(concepto__usuario=usuario, anio=anio)
    movimientos = Movimiento.objects.filter(concepto__usuario=usuario, fecha__year=anio).select_related('concepto', 'deuda')
    if mes:
        previstos = previstos.filter(mes=mes)
        movimientos = movimientos.filter(fecha__month=mes)
    plan = {}
    real = {}
    for p in previstos:
        plan[p.concepto_id] = plan.get(p.concepto_id, Decimal('0')) + p.monto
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
        rows.append({'concepto': c, 'previsto': p, 'real': r, 'diferencia': p-r, 'favorable': favorable,
                     'porcentaje': min(100, max(0, int(r/p*100))) if p else (100 if r else 0)})
        totals[c.tipo] += r
        if c.tipo == 'ingreso':
            previsto_ingreso += p
        else:
            previsto_salida += p
    salidas = totals['gasto'] + totals['ahorro'] + totals['impuesto']
    return {'filas': rows, 'movimientos': movimientos, 'totales': totals, 'salidas': salidas,
            'disponible': totals['ingreso']-salidas, 'previsto_ingreso': previsto_ingreso,
            'previsto_salida': previsto_salida, 'diferencia_salidas': previsto_salida-salidas,
            'deuda_total': sum((d.saldo for d in Deuda.objects.filter(usuario=usuario)), Decimal('0')),
            'mensual': list(monthly.values())}

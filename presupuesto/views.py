from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import ConceptoForm, DeudaForm, MovimientoForm, PresupuestoForm, EjecucionForm, DetalleForm, FilaPlanForm, CopiarPlanForm, TipoForm, MESES
from .models import Concepto, Deuda, Movimiento, PresupuestoMensual, EjecucionMensual, DetalleConcepto, TipoConcepto, ZERO
from .services import resumen, movimientos_efectivos, analisis_deuda, conceptos_del_anio, tiene_reales


def revision_tabla(usuario):
    import hashlib
    import json
    from django.core.serializers.json import DjangoJSONEncoder
    data = [list(TipoConcepto.objects.filter(usuario=usuario).order_by('pk').values()), list(Concepto.objects.filter(usuario=usuario).order_by('pk').values()),
            list(DetalleConcepto.objects.filter(usuario=usuario).order_by('pk').values()),
            list(EjecucionMensual.objects.filter(concepto__usuario=usuario).order_by('pk').values()),
            list(Movimiento.objects.filter(concepto__usuario=usuario).order_by('pk').values()),
            list(Deuda.objects.filter(usuario=usuario).order_by('pk').values()),
            list(PresupuestoMensual.objects.filter(concepto__usuario=usuario).order_by('pk').values())]
    return hashlib.sha256(json.dumps(data, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()


def filas_mensuales(request, context):
    anio, mes = context['anio'], context['mes']
    anteriores = {}
    for m in movimientos_efectivos(request.user, anio, mes):
        anteriores.setdefault(m.concepto_id, []).append(m)
    filas = []
    visibles = set(conceptos_del_anio(request.user, anio).values_list('pk', flat=True))
    for fila in context['filas']:
        concepto = fila['concepto']
        if concepto.pk not in visibles:
            continue
        registros = anteriores.get(concepto.pk, [])
        bloqueada = False
        instance = next((m for m in registros if isinstance(m, EjecucionMensual)), None)
        initial = {}
        if instance is None:
            instance = EjecucionMensual(concepto=concepto, anio=anio, mes=mes)
            if len(registros) == 1:
                for field in EjecucionForm.Meta.fields:
                    setattr(instance, field, getattr(registros[0], field, None))
            elif registros and not bloqueada:
                instance.monto = sum((m.valor_cop for m in registros), ZERO)
                instance.capital = sum((m.capital for m in registros), ZERO)
                instance.intereses = sum((m.intereses for m in registros), ZERO)
                instance.nota = 'Total mensual consolidado de registros anteriores.'
            else:
                initial['monto'] = None
                plan = fila.get('plan_original')
                if plan:
                    instance.moneda = plan.moneda
                    instance.tasa_cambio = plan.tasa_cambio
        form = EjecucionForm(request.POST if request.method == 'POST' else None, instance=instance,
                             initial=initial, prefix=f'c{concepto.pk}', usuario=request.user)
        filas.append({**fila, 'form': form, 'bloqueada': bloqueada, 'saldos': [],
                      'consolidada': len(registros) > 1, 'sin_datos': not registros})
    return filas


def privado(view):
    @never_cache
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if (request.user.tipo_usuario != 'asociado' or request.user.is_staff
                or request.user.is_superuser or request.user.is_admin):
            raise PermissionDenied('El presupuesto personal es exclusivo de los socios.')
        return view(request, *args, **kwargs)
    return wrapper


def periodo(request):
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio', hoy.year))
        mes = int(request.GET.get('mes', hoy.month))
        if not 2000 <= anio <= 2100 or not 0 <= mes <= 12:
            raise ValueError
    except (ValueError, TypeError):
        anio, mes = hoy.year, hoy.month
    return {'anio': anio, 'mes': mes, 'meses': MESES,
            'periodo_nombre': dict(MESES).get(mes, 'Todo el año')}


@privado
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def inicio(request):
    context = periodo(request)
    seleccion = request.GET.get('concepto', '')
    concepto_filtrado = get_object_or_404(Concepto, pk=seleccion, usuario=request.user) if seleccion.isdecimal() else None
    if seleccion and not concepto_filtrado:
        from django.http import Http404
        raise Http404
    context['concepto_id'] = concepto_filtrado.pk if concepto_filtrado else None
    context['concepto_filtrado'] = concepto_filtrado
    if request.method == 'POST':
        from django.http import HttpResponseBadRequest
        try:
            if (int(request.GET.get('anio', 0)) != context['anio']
                    or int(request.GET.get('mes', 0)) != context['mes'] or not context['mes']):
                return HttpResponseBadRequest('Selecciona un mes y año válidos para guardar.')
        except (ValueError, TypeError):
            return HttpResponseBadRequest('Período inválido.')
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
    context.update(resumen(request.user, context['anio'], context['mes'], context['concepto_id']))
    context['analisis_deuda'] = analisis_deuda(request.user, context['anio'], context['mes'], context['concepto_id'])
    elegido = context['analisis_deuda']['mes']
    yy, mm = context['anio'], elegido
    previo = (yy, mm-1) if mm > 1 else (yy-1, 12)
    siguiente = (yy, mm+1) if mm < 12 else (yy+1, 1)
    filtro = f"&concepto={context['concepto_id']}" if context['concepto_id'] else ''
    for name, (year, month) in [('deuda_prev', previo), ('deuda_next', siguiente)]:
        context[name] = f'?anio={year}&mes={month}{filtro}#deuda-capital' if 2000 <= year <= 2100 else None
    context['revision'] = revision_tabla(request.user)
    status = 200
    if context['mes']:
        context['tabla_mes'] = filas_mensuales(request, context)
    if request.method == 'POST':
        filas = [f for f in context['tabla_mes'] if not f['bloqueada']]
        validas = [f['form'].is_valid() for f in filas]
        if request.POST.get('revision') != context['revision']:
            context['error_tabla'] = 'Los datos cambiaron desde que abriste la tabla. Recarga el mes antes de guardar.'
            context['revision'] = request.POST.get('revision', '')
            status = 409
        elif all(validas):
            cambios = [f['form'] for f in filas if f['form'].has_changed()]
            for form in cambios:
                form.save()
            messages.success(request, 'Valores y saldos del mes guardados. Se reemplazaron los importes, sin acumularlos.')
            return redirect(f"{reverse('presupuesto:inicio')}?anio={context['anio']}&mes={context['mes']}{filtro}#comparacion")
        else:
            context['error_tabla'] = 'Revisa los campos señalados. No se guardó ninguna fila.'
    context.pop('movimientos')
    context['conceptos'] = Concepto.objects.filter(usuario=request.user)
    return render(request, 'presupuesto/inicio.html', context, status=status)


@privado
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def concepto(request, pk=None):
    get_user_model().objects.select_for_update().get(pk=request.user.pk)
    obj = get_object_or_404(Concepto, pk=pk, usuario=request.user) if pk else Concepto(usuario=request.user)
    form = ConceptoForm(request.POST or None, instance=obj, usuario=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Concepto guardado.')
        return redirect('presupuesto:conceptos')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar concepto' if pk else 'Nuevo concepto',
                  'volver': reverse('presupuesto:conceptos')})


@privado
@require_http_methods(['GET', 'POST'])
def detalle(request, pk=None):
    obj = get_object_or_404(DetalleConcepto, pk=pk, usuario=request.user) if pk else DetalleConcepto(usuario=request.user)
    form = DetalleForm(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Detalle 2 guardado.')
        return redirect('presupuesto:detalles')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar Detalle 2' if pk else 'Nuevo Detalle 2',
                  'volver': reverse('presupuesto:detalles')})


@privado
@require_http_methods(['GET', 'POST'])
def planificar(request, pk=None):
    context = periodo(request)
    plan = get_object_or_404(PresupuestoMensual, pk=pk, concepto__usuario=request.user) if pk else None
    initial = {'anio': context['anio'], 'mes': context['mes'] or 1, 'moneda': 'COP'}
    if plan:
        initial.update({name: getattr(plan, name) for name in ['anio', 'mes', 'monto', 'moneda', 'tasa_cambio']})
        initial['concepto'] = plan.concepto_id
    form = PresupuestoForm(request.POST or None, usuario=request.user,
                           concepto_id=plan.concepto_id if plan else None, initial=initial)
    if plan:
        for name in ['concepto', 'anio', 'mes']:
            form.fields[name].disabled = True
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        meses = range(data['mes'], 13) if data['repetir'] else [data['mes']]
        with transaction.atomic():
            for mes in meses:
                PresupuestoMensual.objects.update_or_create(
                    concepto=data['concepto'], anio=data['anio'], mes=mes,
                    defaults={name: data[name] for name in ['monto', 'moneda', 'tasa_cambio']})
        messages.success(request, 'Presupuesto guardado. Los valores anteriores de los meses seleccionados fueron reemplazados.')
        return redirect(f"{reverse('presupuesto:planes')}?anio={data['anio']}&mes={data['mes']}")
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar presupuesto' if pk else 'Planificar presupuesto',
                  'es_presupuesto': True, 'volver': reverse('presupuesto:planes'),
                  'ayuda': 'Elige COP o USD. Para USD registra la TRM presupuestada. La comparación y los indicadores se muestran siempre en COP; la ejecución utiliza la TRM que ingreses en la tabla del mes.'})


@privado
@require_http_methods(['GET', 'POST'])
def deuda(request, pk=None):
    # El bloqueo comparte la misma fila que los pagos para evitar sobreabonos concurrentes.
    with transaction.atomic():
        obj = get_object_or_404(Deuda.objects.select_for_update(), pk=pk, usuario=request.user) if pk else Deuda(usuario=request.user)
        form = DeudaForm(request.POST or None, instance=obj)
        if request.method == 'POST' and form.is_valid():
            form.save()
            messages.success(request, 'Deuda guardada.')
            return redirect('presupuesto:deudas')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar deuda' if pk else 'Nueva deuda',
                  'volver': reverse('presupuesto:deudas'),
                  'ayuda': 'Registra el capital que debes a la fecha inicial. Después selecciona esta deuda en la fila del concepto y alimenta su capital e intereses en la tabla mensual.'})


@privado
@require_http_methods(['GET', 'POST'])
def movimiento(request, pk=None):
    with transaction.atomic():
        obj = get_object_or_404(Movimiento.objects.select_for_update(), pk=pk, concepto__usuario=request.user) if pk else Movimiento()
        # Se bloquean ambas deudas al mover un pago entre ellas.
        debt_ids = [obj.deuda_id] if obj.deuda_id else []
        if request.method == 'POST':
            raw = request.POST.get('deuda', '')
            try:
                debt_ids.append(int(raw))
            except (ValueError, TypeError):
                pass
            list(Deuda.objects.select_for_update().filter(usuario=request.user, pk__in=debt_ids).order_by('pk'))
        form = MovimientoForm(request.POST or None, usuario=request.user, instance=obj)
        if request.method == 'POST' and form.is_valid():
            form.save()
            messages.success(request, 'Movimiento guardado.')
            fecha = form.cleaned_data['fecha']
            return redirect(f"{reverse('presupuesto:inicio')}?anio={fecha.year}&mes={fecha.month}#movimientos")
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar movimiento' if pk else 'Nuevo movimiento'})


@privado
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def eliminar(request, tipo, pk):
    get_user_model().objects.select_for_update().get(pk=request.user.pk)
    models = {'tipo': (TipoConcepto, 'usuario'), 'concepto': (Concepto, 'usuario'), 'detalle': (DetalleConcepto, 'usuario'), 'deuda': (Deuda, 'usuario'),
              'movimiento': (Movimiento, 'concepto__usuario'), 'presupuesto': (PresupuestoMensual, 'concepto__usuario')}
    if tipo not in models:
        from django.http import Http404
        raise Http404
    model, owner = models[tipo]
    obj = get_object_or_404(model, pk=pk, **{owner: request.user})
    if tipo == 'presupuesto' and tiene_reales(obj.concepto, obj.anio, obj.mes):
        messages.error(request, 'Este presupuesto tiene datos reales. Puedes editarlo, pero no eliminarlo.')
        return redirect(f"{reverse('presupuesto:planes')}?anio={obj.anio}&mes={obj.mes}")
    if request.method == 'POST':
        try:
            obj.delete()
            messages.success(request, 'Registro eliminado.')
        except ProtectedError:
            messages.error(request, 'Tiene conceptos asociados. Reasígnalos antes de eliminar este tipo.' if tipo == 'tipo' else 'Tiene conceptos asociados. Reasígnalos antes de eliminar este Detalle 2.' if tipo == 'detalle'
                           else 'Tiene registros asociados. Puedes desactivar el concepto para conservar su historial.')
        if tipo == 'presupuesto':
            return redirect(f"{reverse('presupuesto:planes')}?anio={obj.anio}&mes={obj.mes}")
        return redirect({'tipo': 'presupuesto:tipos', 'concepto': 'presupuesto:conceptos', 'detalle': 'presupuesto:detalles', 'deuda': 'presupuesto:deudas',
                         'presupuesto': 'presupuesto:planes'}.get(tipo, 'presupuesto:inicio'))
    return render(request, 'presupuesto/eliminar.html', {'objeto': obj, 'tipo': tipo})


@privado
@require_http_methods(['GET'])
def configuracion(request, seccion):
    if seccion == 'deudas':
        return redirect('presupuesto:inicio')
    context = periodo(request)
    context['seccion'] = seccion
    context['conceptos'] = Concepto.objects.filter(usuario=request.user).select_related('detalle').annotate(
        tiene_reales=Exists(EjecucionMensual.objects.filter(concepto_id=OuterRef('pk')))
        | Exists(Movimiento.objects.filter(concepto_id=OuterRef('pk'))))
    context['tipos'] = TipoConcepto.objects.filter(usuario=request.user)
    context['detalles'] = DetalleConcepto.objects.filter(usuario=request.user)
    context['deudas'] = Deuda.objects.filter(usuario=request.user)
    context['planes'] = PresupuestoMensual.objects.filter(concepto__usuario=request.user, anio=context['anio']).select_related('concepto').order_by('mes', 'concepto__nombre')
    if context['mes']:
        context['planes'] = context['planes'].filter(mes=context['mes'])
    return render(request, 'presupuesto/configuracion.html', context)


@privado
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def planificacion_tabla(request):
    context = periodo(request)
    context['seccion'] = 'planes'
    if request.method == 'POST':
        from django.http import HttpResponseBadRequest
        try:
            if (int(request.GET.get('anio', 0)) != context['anio']
                    or int(request.GET.get('mes', 0)) != context['mes'] or not context['mes']):
                return HttpResponseBadRequest('Selecciona un año y un mes válidos.')
        except (ValueError, TypeError):
            return HttpResponseBadRequest('Período inválido.')
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
    conceptos = list(conceptos_del_anio(request.user, context['anio']))
    planes = list(PresupuestoMensual.objects.filter(concepto__usuario=request.user, anio=context['anio']))
    mapa = {(p.concepto_id, p.mes): p for p in planes}
    context['revision'] = revision_tabla(request.user)
    copia_destino = request.method == 'POST' and request.POST.get('accion') == 'copiar_destino'
    context['copiando_destino'] = copia_destino
    context['copia_form'] = CopiarPlanForm(request.POST if copia_destino else None,
        initial={'anio_destino': context['anio']})
    context['replicar'] = request.POST.get('replicar') == 'on' and not copia_destino
    filas = []
    for c in conceptos:
        plan = mapa.get((c.pk, context['mes']))
        initial = {name: getattr(plan, name) for name in ['monto', 'moneda', 'tasa_cambio']} if plan else {'moneda': 'COP', 'tasa_cambio': 1}
        form = FilaPlanForm(request.POST if request.method == 'POST' else None,
                            concepto=c, initial=initial, prefix=f'p{c.pk}')
        anual = [mapa.get((c.pk, numero)) for numero in range(1, 13)]
        filas.append({'concepto': c, 'plan': plan, 'form': form,
                      'reales': tiene_reales(c, context['anio'], context['mes']) if context['mes'] else False,
                      'anual': anual, 'tiene_plan': any(anual),
                      'total_cop': sum((p.valor_cop for p in anual if p), ZERO),
                      'total_usd': sum((p.monto for p in anual if p and p.moneda == 'USD'), ZERO),
                      'con_usd': any(p and p.moneda == 'USD' for p in anual)})
    context['filas_plan'] = filas
    status = 200
    if request.method == 'POST':
        validas = [f['form'].is_valid() for f in filas]
        if request.POST.get('revision') != context['revision']:
            context['error_tabla'] = 'La información cambió en otra pestaña. Recarga antes de guardar.'
            context['revision'] = request.POST.get('revision', '')
            status = 409
        elif all(validas):
            seleccionadas = [f for f in filas if f['form'].cleaned_data['seleccionar']]
            if copia_destino:
                destino_valido = context['copia_form'].is_valid()
                if destino_valido:
                    destino = context['copia_form'].cleaned_data
                    if (destino['anio_destino'], destino['mes_destino']) == (context['anio'], context['mes']):
                        context['copia_form'].add_error('mes_destino', 'El destino debe ser diferente del mes de origen.')
                if not seleccionadas:
                    context['error_tabla'] = 'Marca las filas de la columna Copiar; usa la casilla superior para seleccionarlas todas.'
                if context['copia_form'].errors:
                    context['error_tabla'] = 'Revisa el período de destino y confirma la copia. No se guardó ninguna fila.'

            if context['replicar'] and not seleccionadas:
                context['error_tabla'] = 'Selecciona los conceptos que deseas copiar a los meses siguientes.'
            for fila in filas:
                data = fila['form'].cleaned_data
                if data['monto'] is None and ((not copia_destino and fila['plan']) or ((context['replicar'] or copia_destino) and data['seleccionar'])):
                    fila['form'].add_error('monto', 'Indica un importe, incluido 0. Para quitar un presupuesto sin reales utiliza Eliminar.')
            if not context.get('error_tabla') and not any(f['form'].errors for f in filas):
                if copia_destino:
                    destino = context['copia_form'].cleaned_data
                    for fila in seleccionadas:
                        data = fila['form'].cleaned_data
                        PresupuestoMensual.objects.update_or_create(concepto=fila['concepto'],
                            anio=destino['anio_destino'], mes=destino['mes_destino'],
                            defaults={name: data[name] for name in ['monto', 'moneda', 'tasa_cambio']})
                    nombre_mes = dict(MESES)[destino['mes_destino']]
                    messages.success(request, f"Presupuesto copiado a {nombre_mes} {destino['anio_destino']}: {len(seleccionadas)} conceptos. El mes de origen y los datos reales se conservan.")
                    return redirect(f"{reverse('presupuesto:planes')}?anio={destino['anio_destino']}&mes={destino['mes_destino']}")
                guardados = 0
                for fila in filas:
                    data, plan = fila['form'].cleaned_data, fila['plan']
                    if data['monto'] is None:
                        continue
                    valores = {name: data[name] for name in ['monto', 'moneda', 'tasa_cambio']}
                    cambio = plan is None or any(getattr(plan, name) != value for name, value in valores.items())
                    copiar = context['replicar'] and data['seleccionar']
                    if not cambio and not copiar:
                        continue
                    meses = range(context['mes'], 13) if copiar else [context['mes']]
                    for numero in meses:
                        PresupuestoMensual.objects.update_or_create(concepto=fila['concepto'],
                            anio=context['anio'], mes=numero, defaults=valores)
                        guardados += 1
                messages.success(request, f'Presupuesto guardado: {guardados} valores actualizados. Los datos reales se conservan.')
                return redirect(f"{reverse('presupuesto:planes')}?anio={context['anio']}&mes={context['mes']}")
            if not context.get('error_tabla'):
                context['error_tabla'] = 'Revisa los campos señalados. No se guardó ninguna fila.'
        else:
            context['error_tabla'] = 'Revisa los campos señalados. No se guardó ninguna fila.'
    return render(request, 'presupuesto/planificacion_tabla.html', context, status=status)


@privado
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def tipo_concepto(request, pk=None):
    get_user_model().objects.select_for_update().get(pk=request.user.pk)
    obj = get_object_or_404(TipoConcepto, pk=pk, usuario=request.user) if pk else TipoConcepto(usuario=request.user)
    form = TipoForm(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Tipo guardado.')
        return redirect('presupuesto:tipos')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar tipo' if pk else 'Nuevo tipo', 'volver': reverse('presupuesto:tipos')})

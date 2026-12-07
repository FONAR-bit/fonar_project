from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import ConceptoForm, DeudaForm, MovimientoForm, PresupuestoForm, MESES
from .models import Concepto, Deuda, Movimiento, PresupuestoMensual
from .services import resumen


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
@require_http_methods(['GET'])
def inicio(request):
    context = periodo(request)
    context.update(resumen(request.user, context['anio'], context['mes']))
    context['pagina'] = Paginator(context.pop('movimientos'), 20).get_page(request.GET.get('pagina'))
    context['conceptos'] = Concepto.objects.filter(usuario=request.user)
    context['deudas'] = Deuda.objects.filter(usuario=request.user)
    context['planes'] = PresupuestoMensual.objects.filter(concepto__usuario=request.user, anio=context['anio']).select_related('concepto').order_by('mes', 'concepto__nombre')
    if context['mes']:
        context['planes'] = context['planes'].filter(mes=context['mes'])
    return render(request, 'presupuesto/inicio.html', context)


@privado
@require_http_methods(['GET', 'POST'])
def concepto(request, pk=None):
    obj = get_object_or_404(Concepto, pk=pk, usuario=request.user) if pk else Concepto(usuario=request.user)
    form = ConceptoForm(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Concepto guardado.')
        return redirect('presupuesto:inicio')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar concepto' if pk else 'Nuevo concepto'})


@privado
@require_http_methods(['GET', 'POST'])
def planificar(request):
    context = periodo(request)
    form = PresupuestoForm(request.POST or None, usuario=request.user,
                           initial={'anio': context['anio'], 'mes': context['mes'] or 1})
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        meses = range(data['mes'], 13) if data['repetir'] else [data['mes']]
        with transaction.atomic():
            for mes in meses:
                PresupuestoMensual.objects.update_or_create(
                    concepto=data['concepto'], anio=data['anio'], mes=mes, defaults={'monto': data['monto']})
        messages.success(request, 'Presupuesto guardado. Los valores anteriores de los meses seleccionados fueron reemplazados.')
        return redirect(f"{reverse('presupuesto:inicio')}?anio={data['anio']}&mes={data['mes']}")
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Planificar presupuesto',
                  'ayuda': 'Los importes se registran en COP. Para corregir un mes, guarda de nuevo el mismo concepto y período.'})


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
            return redirect('presupuesto:inicio')
    return render(request, 'presupuesto/form.html', {'form': form, 'titulo': 'Editar deuda' if pk else 'Nueva deuda',
                  'ayuda': 'Registra el capital que debes a la fecha inicial. Los pagos se descuentan al crear movimientos asociados a esta deuda.'})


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
def eliminar(request, tipo, pk):
    models = {'concepto': (Concepto, 'usuario'), 'deuda': (Deuda, 'usuario'),
              'movimiento': (Movimiento, 'concepto__usuario'), 'presupuesto': (PresupuestoMensual, 'concepto__usuario')}
    if tipo not in models:
        from django.http import Http404
        raise Http404
    model, owner = models[tipo]
    obj = get_object_or_404(model, pk=pk, **{owner: request.user})
    if request.method == 'POST':
        try:
            obj.delete()
            messages.success(request, 'Registro eliminado.')
        except ProtectedError:
            messages.error(request, 'Tiene registros asociados. Puedes desactivar el concepto para conservar su historial.')
        return redirect('presupuesto:inicio')
    return render(request, 'presupuesto/eliminar.html', {'objeto': obj, 'tipo': tipo})

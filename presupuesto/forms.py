from django import forms
from decimal import Decimal
from django.db.models import Q
from django.utils import timezone

from .models import Concepto, Deuda, Movimiento, EjecucionMensual, DetalleConcepto, TipoConcepto

MESES = [(1, 'Enero'), (2, 'Febrero'), (3, 'Marzo'), (4, 'Abril'), (5, 'Mayo'), (6, 'Junio'), (7, 'Julio'), (8, 'Agosto'), (9, 'Septiembre'), (10, 'Octubre'), (11, 'Noviembre'), (12, 'Diciembre')]


class StyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = ('form-check-input' if isinstance(field.widget, forms.CheckboxInput)
                                          else 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')


class ConceptoForm(StyledForm):
    class Meta:
        model = Concepto
        fields = ['nombre', 'tipo_personal', 'detalle', 'activo']
        help_texts = {'detalle': 'Categoría propia, por ejemplo Créditos bancarios o Servicios públicos. Su configuración determina si cuenta como deuda de capital.'}

    def __init__(self, *args, usuario, **kwargs):
        instance = kwargs.get('instance')
        legacy = args[0].get('tipo') if args and args[0] is not None and 'tipo_personal' not in args[0] else None
        empty = not TipoConcepto.objects.filter(usuario=usuario).exists()
        defaults = {}
        for codigo, nombre in Concepto.TIPOS:
            if empty or legacy == codigo or (instance and not instance.tipo_personal_id and instance.tipo == codigo):
                defaults[codigo], _ = TipoConcepto.objects.get_or_create(usuario=usuario, nombre=nombre,
                    defaults={'naturaleza': 'ingreso' if codigo == 'ingreso' else 'salida'})
        if legacy in defaults:
            data = args[0].copy()
            data['tipo_personal'] = defaults[legacy].pk
            args = (data,) + args[1:]
        super().__init__(*args, **kwargs)
        if not self.instance.tipo_personal_id and self.instance.tipo in defaults:
            self.initial['tipo_personal'] = defaults[self.instance.tipo].pk
        self.fields['detalle'].queryset = DetalleConcepto.objects.filter(usuario=usuario)
        self.fields['tipo_personal'].queryset = TipoConcepto.objects.filter(usuario=usuario)
        self.fields['tipo_personal'].required = True
        self.fields['tipo_personal'].help_text = 'Crea o edita tus opciones en la sección Tipos.'


    def clean(self):
        data = super().clean()
        tipo = data.get('tipo_personal')
        if tipo and not self.instance.pk:
            self.instance.tipo = 'ingreso' if tipo.naturaleza == 'ingreso' else 'gasto'
        return data

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre']
        if Concepto.objects.filter(usuario_id=self.instance.usuario_id, nombre=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya tienes un concepto con este nombre.')
        return nombre


class TipoForm(StyledForm):
    class Meta:
        model = TipoConcepto
        fields = ['nombre', 'naturaleza']
        labels = {'naturaleza': 'Movimiento de dinero'}
        help_texts = {'naturaleza': 'Determina los indicadores y colores. Con datos reales se conserva la dirección para proteger el historial.'}

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre']
        if TipoConcepto.objects.filter(usuario=self.instance.usuario, nombre=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya tienes un tipo con este nombre.')
        return nombre


class DetalleForm(StyledForm):
    class Meta:
        model = DetalleConcepto
        fields = ['nombre', 'suma_deuda']
        help_texts = {'suma_deuda': 'Los saldos mensuales de los conceptos de gasto de esta categoría se incluirán en los KPI de deuda. Cambiar esta opción reclasifica también su historial.'}

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre']
        if DetalleConcepto.objects.filter(usuario_id=self.instance.usuario_id, nombre=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya tienes una categoría con este nombre.')
        return nombre


class PresupuestoForm(forms.Form):
    concepto = forms.ModelChoiceField(queryset=Concepto.objects.none())
    anio = forms.IntegerField(min_value=2000, max_value=2100, label='Año')
    mes = forms.TypedChoiceField(choices=MESES, coerce=int)
    monto = forms.DecimalField(max_digits=16, decimal_places=2, min_value=0, label='Valor presupuestado (moneda seleccionada)')
    moneda = forms.ChoiceField(choices=[('COP', 'COP'), ('USD', 'USD')], initial='COP')
    tasa_cambio = forms.DecimalField(max_digits=12, decimal_places=6, min_value=Decimal('0.000001'),
                                    required=False, label='TRM presupuestada (COP por USD)',
                                    help_text='Para USD indica cuántos COP equivale un dólar. Para COP se utiliza 1.')
    repetir = forms.BooleanField(required=False, label='Aplicar también a los meses restantes del año',
                                help_text='Reemplaza los importes existentes de este concepto desde el mes seleccionado hasta diciembre.')

    def __init__(self, *args, usuario, concepto_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['concepto'].queryset = Concepto.objects.filter(usuario=usuario).filter(Q(activo=True) | Q(pk=concepto_id))
        for field in self.fields.values():
            field.widget.attrs['class'] = ('form-check-input' if isinstance(field.widget, forms.CheckboxInput)
                                          else 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')

    def clean(self):
        data = super().clean()
        if data.get('moneda') == 'COP':
            data['tasa_cambio'] = Decimal('1')
        elif data.get('moneda') == 'USD' and not data.get('tasa_cambio') and 'tasa_cambio' not in self.errors:
            self.add_error('tasa_cambio', 'Indica una TRM positiva para el presupuesto USD.')
        return data


class CopiarPlanForm(forms.Form):
    anio_destino = forms.IntegerField(required=False, min_value=2000, max_value=2100,
        label='Año de destino', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    mes_destino = forms.TypedChoiceField(required=False, choices=[('', 'Selecciona un mes')] + MESES,
        coerce=int, label='Mes de destino', widget=forms.Select(attrs={'class': 'form-select'}))
    confirmar_copia = forms.BooleanField(required=False,
        label='Confirmo reemplazar los presupuestos de las filas seleccionadas en el mes de destino.',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))

    def clean(self):
        data = super().clean()
        for name in ('anio_destino', 'mes_destino'):
            if not data.get(name) and name not in self.errors:
                self.add_error(name, 'Selecciona el período de destino.')
        if not data.get('confirmar_copia'):
            self.add_error('confirmar_copia', 'Confirma el reemplazo de los presupuestos del destino.')
        return data


class FilaPlanForm(forms.Form):
    presente = forms.CharField(widget=forms.HiddenInput, initial='1')
    seleccionar = forms.BooleanField(required=False, label='Copiar a meses siguientes')
    monto = forms.DecimalField(required=False, max_digits=16, decimal_places=2, min_value=0, label='Presupuesto')
    moneda = forms.ChoiceField(choices=[('COP', 'COP'), ('USD', 'USD')], initial='COP')
    tasa_cambio = forms.DecimalField(required=False, max_digits=12, decimal_places=6,
                                    min_value=Decimal('0.000001'), label='TRM presupuestada')

    def __init__(self, *args, concepto, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-check-input' if name == 'seleccionar' else 'form-select' if name == 'moneda' else 'form-control'
            field.widget.attrs['aria-label'] = f'{concepto.nombre}: {field.label or name}'

    def clean(self):
        data = super().clean()
        if data.get('moneda') == 'COP':
            data['tasa_cambio'] = Decimal('1')
        elif data.get('monto') is not None and data.get('moneda') == 'USD' and not data.get('tasa_cambio') and 'tasa_cambio' not in self.errors:
            self.add_error('tasa_cambio', 'Indica una TRM positiva para USD.')
        return data


class DeudaForm(StyledForm):
    class Meta:
        model = Deuda
        fields = ['nombre', 'fecha_inicial', 'saldo_inicial']
        labels = {'fecha_inicial': 'Fecha del saldo inicial', 'saldo_inicial': 'Saldo inicial de capital (COP)'}
        widgets = {'fecha_inicial': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})}


class MovimientoForm(StyledForm):
    class Meta:
        model = Movimiento
        fields = ['fecha', 'concepto', 'monto', 'moneda', 'tasa_cambio', 'descuentos', 'deuda', 'capital', 'intereses', 'nota']
        labels = {'monto': 'Valor original', 'tasa_cambio': 'COP por cada USD', 'descuentos': 'Descuentos en moneda original',
                  'capital': 'Abono a capital (COP)', 'intereses': 'Intereses pagados (COP)'}
        widgets = {'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})}
        help_texts = {'deuda': 'Opcional. Para pagos de deudas, usa un concepto de gasto y moneda COP.',
                      'tasa_cambio': 'Obligatoria para USD. En COP se utiliza 1.',
                      'descuentos': 'Solo para ingresos. El neto es valor original menos descuentos.'}

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        own_concept = self.instance.concepto_id if self.instance.pk else None
        self.fields['concepto'].queryset = Concepto.objects.filter(usuario=usuario).filter(Q(activo=True) | Q(pk=own_concept))
        self.fields['deuda'].queryset = Deuda.objects.filter(usuario=usuario)
        self.fields['fecha'].initial = timezone.localdate()

    def clean(self):
        data = super().clean()
        if data.get('moneda') == 'COP':
            data['tasa_cambio'] = 1
        return data


class EjecucionForm(StyledForm):
    presente = forms.CharField(widget=forms.HiddenInput, initial='1')

    class Meta:
        model = EjecucionMensual
        fields = ['monto', 'moneda', 'tasa_cambio', 'descuentos', 'capital', 'intereses', 'saldo_deuda', 'nota']
        labels = {'monto': 'Valor del mes', 'tasa_cambio': 'COP por USD', 'capital': 'Abono a capital',
                  'intereses': 'Intereses', 'descuentos': 'Descuentos', 'saldo_deuda': 'Saldo al mes COP'}

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ['monto', 'capital', 'intereses', 'descuentos', 'tasa_cambio']:
            self.fields[name].required = False
        for name, field in self.fields.items():
            field.widget.attrs['aria-label'] = f'{self.instance.concepto.nombre}: {field.label or name}'

    def clean(self):
        data = super().clean()
        for name in ['monto', 'capital', 'intereses', 'descuentos']:
            if name not in self.errors and data.get(name) is None:
                data[name] = 0
        if data.get('moneda') == 'COP':
            data['tasa_cambio'] = 1
        elif data.get('moneda') == 'USD' and not data.get('tasa_cambio') and 'tasa_cambio' not in self.errors:
            self.add_error('tasa_cambio', 'Indica la tasa de cambio del mes para USD.')
        return data

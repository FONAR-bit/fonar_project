from django import forms
from django.db.models import Q
from django.utils import timezone

from .models import Concepto, Deuda, Movimiento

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
        fields = ['nombre', 'tipo', 'activo']


class PresupuestoForm(forms.Form):
    concepto = forms.ModelChoiceField(queryset=Concepto.objects.none())
    anio = forms.IntegerField(min_value=2000, max_value=2100, label='Año')
    mes = forms.TypedChoiceField(choices=MESES, coerce=int)
    monto = forms.DecimalField(max_digits=16, decimal_places=2, min_value=0, label='Valor presupuestado (COP)')
    repetir = forms.BooleanField(required=False, label='Aplicar también a los meses restantes del año',
                                help_text='Reemplaza los importes existentes de este concepto desde el mes seleccionado hasta diciembre.')

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['concepto'].queryset = Concepto.objects.filter(usuario=usuario, activo=True)
        for field in self.fields.values():
            field.widget.attrs['class'] = ('form-check-input' if isinstance(field.widget, forms.CheckboxInput)
                                          else 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')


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

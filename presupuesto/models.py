from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

ZERO = Decimal('0.00')


class DetalleConcepto(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=100)
    suma_deuda = models.BooleanField(default=False, verbose_name='Suma a deudas de capital')

    class Meta:
        ordering = ['nombre']
        constraints = [models.UniqueConstraint(fields=['usuario', 'nombre'], name='detalle_usuario_nombre')]

    def __str__(self):
        return self.nombre


class TipoConcepto(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=100)
    naturaleza = models.CharField(max_length=7, choices=[('ingreso', 'Ingreso de dinero'), ('salida', 'Salida de dinero')])

    class Meta:
        ordering = ['nombre']
        constraints = [models.UniqueConstraint(fields=['usuario', 'nombre'], name='tipo_usuario_nombre')]

    def __str__(self):
        return f'{self.nombre} ({self.get_naturaleza_display()})'

    def clean(self):
        if self.pk:
            anterior = TipoConcepto.objects.get(pk=self.pk)
            if anterior.naturaleza != self.naturaleza:
                conceptos = self.conceptos.all()
                if (Movimiento.objects.filter(concepto__in=conceptos).exists()
                        or EjecucionMensual.objects.filter(concepto__in=conceptos).exists()):
                    raise ValidationError({'naturaleza': 'Este tipo tiene datos reales. Conserva su dirección y crea otro tipo para no reclasificar el historial.'})


class Concepto(models.Model):
    TIPOS = [('ingreso', 'Ingreso'), ('gasto', 'Gasto'), ('ahorro', 'Ahorro'), ('impuesto', 'Impuesto')]
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    tipo_personal = models.ForeignKey(TipoConcepto, on_delete=models.PROTECT, null=True, blank=True, related_name='conceptos', verbose_name='Tipo')
    activo = models.BooleanField(default=True)
    detalle = models.ForeignKey(DetalleConcepto, on_delete=models.PROTECT, null=True, blank=True,
                               related_name='conceptos', verbose_name='Detalle 2')

    class Meta:
        ordering = ['tipo', 'nombre']
        constraints = [models.UniqueConstraint(fields=['usuario', 'nombre'], name='pres_concepto_usuario_nombre')]

    def __str__(self):
        return f'{self.nombre} ({self.get_tipo_display()})'

    @property
    def tipo_calculo(self):
        if self.tipo_personal_id:
            if self.tipo_personal.naturaleza == 'ingreso':
                return 'ingreso'
            return self.tipo if self.tipo in ('ahorro', 'impuesto') else 'gasto'
        return self.tipo

    def get_tipo_display(self):
        return self.tipo_personal.nombre if self.tipo_personal_id else dict(self.TIPOS).get(self.tipo, self.tipo)

    def clean(self):
        if self.tipo_personal_id and self.tipo_personal.usuario_id != self.usuario_id:
            raise ValidationError({'tipo_personal': 'Selecciona un tipo propio.'})
        if self.detalle_id and self.detalle.usuario_id != self.usuario_id:
            raise ValidationError({'detalle': 'Selecciona un Detalle 2 propio.'})
        if self.pk:
            anterior = Concepto.objects.get(pk=self.pk)
            if (anterior.tipo_calculo == 'ingreso') != (self.tipo_calculo == 'ingreso') and (self.movimientos.exists() or self.presupuestos.exists() or self.ejecuciones.exists()):
                raise ValidationError({'tipo_personal': 'El concepto ya tiene registros. Crea otro concepto para cambiar de tipo.'})


class PresupuestoMensual(models.Model):
    concepto = models.ForeignKey(Concepto, on_delete=models.PROTECT, related_name='presupuestos')
    anio = models.PositiveIntegerField(validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    mes = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    monto = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(ZERO)])
    moneda = models.CharField(max_length=3, choices=[('COP', 'COP'), ('USD', 'USD')], default='COP')
    tasa_cambio = models.DecimalField(max_digits=12, decimal_places=6, default=1,
                                    validators=[MinValueValidator(Decimal('0.000001'))])

    @property
    def valor_cop(self):
        tasa = self.tasa_cambio if self.moneda == 'USD' else Decimal('1')
        return (self.monto * tasa).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def __str__(self):
        return f'{self.concepto.nombre} · {self.mes:02d}/{self.anio} · {self.moneda} {self.monto}'

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['concepto', 'anio', 'mes'], name='pres_concepto_periodo'),
            models.CheckConstraint(condition=models.Q(mes__gte=1, mes__lte=12), name='pres_mes_valido'),
            models.CheckConstraint(condition=models.Q(monto__gte=0), name='pres_monto_no_negativo'),
        ]


class Deuda(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=100)
    fecha_inicial = models.DateField()
    saldo_inicial = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])

    class Meta:
        ordering = ['nombre']

    @property
    def capital_pagado(self):
        from .services import movimientos_efectivos
        return sum((m.capital for m in movimientos_efectivos(self.usuario) if m.deuda_id == self.pk), ZERO)

    @property
    def saldo(self):
        return self.saldo_inicial - self.capital_pagado

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.pk:
            if self.saldo_inicial is not None and self.saldo_inicial < self.capital_pagado:
                raise ValidationError({'saldo_inicial': 'El saldo inicial no puede ser menor que el capital ya abonado.'})
            from .services import movimientos_efectivos
            if self.fecha_inicial and any(m.fecha < self.fecha_inicial for m in movimientos_efectivos(self.usuario) if m.deuda_id == self.pk):
                raise ValidationError({'fecha_inicial': 'Existen pagos anteriores a esta fecha.'})


class Movimiento(models.Model):
    concepto = models.ForeignKey(Concepto, on_delete=models.PROTECT, related_name='movimientos')
    fecha = models.DateField()
    monto = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    moneda = models.CharField(max_length=3, choices=[('COP', 'COP'), ('USD', 'USD')], default='COP')
    tasa_cambio = models.DecimalField(max_digits=12, decimal_places=6, default=1, validators=[MinValueValidator(Decimal('0.000001'))])
    descuentos = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    deuda = models.ForeignKey(Deuda, on_delete=models.PROTECT, null=True, blank=True, related_name='movimientos')
    capital = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    intereses = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    nota = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-fecha', '-pk']

    def __str__(self):
        return f'{self.concepto.nombre} · {self.fecha:%d/%m/%Y} · {self.moneda} {self.monto}'

    @property
    def valor_cop(self):
        tasa = self.tasa_cambio if self.moneda == 'USD' else Decimal('1')
        return ((self.monto - self.descuentos) * tasa).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def clean(self):
        if self.monto is None or self.descuentos is None:
            return
        errors = {}
        if self.descuentos > self.monto:
            errors['descuentos'] = 'Los descuentos no pueden superar el valor original.'
        if self.concepto_id and self.concepto.tipo_calculo != 'ingreso' and self.descuentos:
            errors['descuentos'] = 'Los descuentos solo aplican a ingresos.'
        if self.moneda == 'COP':
            self.tasa_cambio = Decimal('1')
        if self.deuda_id:
            deuda = self.deuda
            if self.concepto_id and deuda.usuario_id != self.concepto.usuario_id:
                errors['deuda'] = 'Selecciona una deuda propia.'
            if self.moneda != 'COP' or (self.concepto_id and self.concepto.tipo_calculo == 'ingreso'):
                errors['deuda'] = 'Los pagos de deudas deben registrarse como gasto en COP.'
            if self.fecha and self.fecha < deuda.fecha_inicial:
                errors['fecha'] = 'El pago no puede ser anterior al saldo inicial de la deuda.'
            if self.capital is not None and self.intereses is not None:
                if self.capital + self.intereses != self.monto:
                    errors['capital'] = 'Capital más intereses debe ser igual al valor del pago.'
                from .services import movimientos_efectivos
                pagado = sum((m.capital for m in movimientos_efectivos(deuda.usuario)
                              if m.deuda_id == deuda.pk and not (isinstance(m, Movimiento) and m.pk == self.pk)), ZERO)
                if pagado + self.capital > deuda.saldo_inicial:
                    errors['capital'] = 'El abono supera el saldo de capital pendiente.'
        elif self.capital or self.intereses:
            errors['deuda'] = 'Selecciona la deuda a la que corresponde el capital y los intereses.'
        if errors:
            raise ValidationError(errors)


class EjecucionMensual(models.Model):
    """Un valor editable por concepto/mes; conserva los registros previos."""
    concepto = models.ForeignKey(Concepto, on_delete=models.PROTECT, related_name='ejecuciones')
    anio = models.PositiveIntegerField(validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    mes = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    monto = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    moneda = models.CharField(max_length=3, choices=[('COP', 'COP'), ('USD', 'USD')], default='COP')
    tasa_cambio = models.DecimalField(max_digits=12, decimal_places=6, default=1, validators=[MinValueValidator(Decimal('0.000001'))])
    descuentos = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    deuda = models.ForeignKey(Deuda, on_delete=models.PROTECT, null=True, blank=True, related_name='ejecuciones')
    capital = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    intereses = models.DecimalField(max_digits=16, decimal_places=2, default=0, validators=[MinValueValidator(ZERO)])
    saldo_deuda = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True,
                                    validators=[MinValueValidator(ZERO)])
    nota = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['concepto', 'anio', 'mes'], name='ejecucion_concepto_periodo'),
            models.CheckConstraint(condition=models.Q(mes__gte=1, mes__lte=12), name='ejecucion_mes_valido'),
            models.CheckConstraint(condition=models.Q(monto__gte=0), name='ejecucion_monto_no_negativo'),
        ]

    @property
    def fecha(self):
        from calendar import monthrange
        from datetime import date
        return date(self.anio, self.mes, monthrange(self.anio, self.mes)[1])

    @property
    def valor_cop(self):
        tasa = self.tasa_cambio if self.moneda == 'USD' else Decimal('1')
        return ((self.monto - self.descuentos) * tasa).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def clean(self):
        errors = {}
        if self.moneda == 'COP':
            self.tasa_cambio = Decimal('1')
        if self.monto is not None and self.descuentos is not None:
            if self.descuentos > self.monto:
                errors['descuentos'] = 'Los descuentos no pueden superar el valor.'
            if self.concepto_id and self.concepto.tipo_calculo != 'ingreso' and self.descuentos:
                errors['descuentos'] = 'Los descuentos solo aplican a ingresos.'
        if self.concepto_id and self.concepto.tipo_calculo == 'ingreso' and self.saldo_deuda is not None:
            errors['saldo_deuda'] = 'El saldo de deuda corresponde a un concepto de gasto.'
        # Capital e intereses son datos informativos del mes. El saldo se declara
        # directamente y no se calcula a partir de una deuda configurada aparte.
        if errors:
            raise ValidationError(errors)

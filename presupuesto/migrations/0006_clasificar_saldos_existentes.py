from django.db import migrations


def clasificar_saldos(apps, schema_editor):
    Concepto = apps.get_model('presupuesto', 'Concepto')
    Detalle = apps.get_model('presupuesto', 'DetalleConcepto')
    Ejecucion = apps.get_model('presupuesto', 'EjecucionMensual')
    db = schema_editor.connection.alias
    con_saldo = Ejecucion.objects.using(db).filter(
        saldo_deuda__isnull=False, concepto__tipo='gasto').values_list('concepto_id', flat=True)
    for concepto in Concepto.objects.using(db).filter(pk__in=con_saldo, detalle__isnull=True):
        detalle, _ = Detalle.objects.using(db).get_or_create(
            usuario_id=concepto.usuario_id, nombre='Deudas de capital', defaults={'suma_deuda': True})
        concepto.detalle_id = detalle.pk
        concepto.save(using=db, update_fields=['detalle'])


class Migration(migrations.Migration):
    dependencies = [('presupuesto', '0005_detalleconcepto_concepto_detalle_and_more')]
    operations = [migrations.RunPython(clasificar_saldos, migrations.RunPython.noop)]

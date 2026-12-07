from django.db import migrations


def migrar(apps, schema_editor):
    Concepto = apps.get_model('presupuesto', 'Concepto')
    Tipo = apps.get_model('presupuesto', 'TipoConcepto')
    for usuario in Concepto.objects.values_list('usuario_id', flat=True).distinct():
        for codigo, nombre in [('ingreso', 'Ingreso'), ('gasto', 'Gasto'), ('ahorro', 'Ahorro'), ('impuesto', 'Impuesto')]:
            tipo, _ = Tipo.objects.get_or_create(usuario_id=usuario, nombre=nombre,
                defaults={'naturaleza': 'ingreso' if codigo == 'ingreso' else 'salida'})
            Concepto.objects.filter(usuario_id=usuario, tipo=codigo, tipo_personal__isnull=True).update(tipo_personal=tipo)


class Migration(migrations.Migration):
    dependencies = [('presupuesto', '0007_tipoconcepto_concepto_tipo_personal_and_more')]
    operations = [migrations.RunPython(migrar, migrations.RunPython.noop)]

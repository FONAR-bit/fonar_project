# Presupuesto personal

El socio dispone de `/mi-presupuesto/`. Cada cuenta comienza sin conceptos,
deudas ni movimientos. No se importan los datos personales del Excel de referencia.

## Uso

1. Crear conceptos propios de ingreso, gasto, ahorro o impuesto.
2. Planificar importes en COP por concepto, año y mes. Guardar nuevamente un
   período reemplaza su importe. La casilla de repetición reemplaza los meses
   restantes del mismo año, incluyendo el mes seleccionado.
3. Registrar movimientos con fecha y concepto. Los ingresos pueden tener
   descuentos en su moneda original. El neto USD se convierte usando COP/USD;
   los movimientos COP usan tasa 1. Los cálculos mantienen dos decimales.
4. Para una deuda, registrar su saldo inicial de capital y su fecha en COP.
   Registrar cada pago como movimiento de gasto COP vinculado a esa deuda:
   monto = capital + intereses. El saldo descuenta exclusivamente capital.
   Un pago de deuda ya es una salida y no se suma otra vez.
5. Consultar un mes o todo el año. Los saldos de deuda muestran todos los pagos
   registrados, independientemente del período seleccionado. No constituyen
   un saldo histórico al corte. Los importes presupuestados pueden eliminarse
   individualmente desde el detalle de comparación.

Los conceptos usados no pueden cambiar de tipo ni eliminarse. Pueden desactivarse
conservando el historial; no estarán disponibles para nuevos movimientos ni planes.
Las deudas con movimientos asociados no pueden eliminarse. Los movimientos
pueden corregirse o eliminarse y el saldo se calcula nuevamente.

## Privacidad

El módulo es exclusivo de socios (`tipo_usuario = asociado`). Las cuentas de
terceros no ven el menú y reciben 403 en todas sus rutas, incluso con registros
previos. No se eliminan esos registros si cambia el tipo de usuario.
Todas las vistas exigen sesión y niegan acceso a `is_admin`, `is_staff` e
`is_superuser`. Las consultas y los selectores se restringen al propietario;
los identificadores de otro socio devuelven 404. Los modelos no se registran
en Django Admin y no se consultan desde `dashboard`. Las eliminaciones requieren
POST con CSRF y confirmación; las respuestas del módulo impiden caché.

Este aislamiento cubre la aplicación. No es cifrado de extremo a extremo:
un operador con acceso directo a la base de datos o al servidor puede leer los
registros. La recuperación de cuentas conserva las capacidades existentes.

## Verificación local sin Railway

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py check --settings=fonar_project.test_settings
.venv/bin/python manage.py makemigrations presupuesto --check --dry-run --settings=fonar_project.test_settings
.venv/bin/python manage.py test --settings=fonar_project.test_settings
```

`test_settings` reemplaza la conexión por SQLite en memoria antes de ejecutar
cualquier consulta. Las pruebas no leen ni escriben en Railway. El servicio usa
transacciones y bloqueos de deuda en PostgreSQL para serializar abonos; SQLite
no verifica el comportamiento de esos bloqueos concurrentes.

Validación de esta entrega: 19 pruebas automáticas y cuatro vistas renderizadas
con datos ficticios. Pendiente: inspección visual en navegador de escritorio y
celular, y prueba de concurrencia en PostgreSQL. El navegador del entorno de
preparación no estuvo disponible.

La revisión general de migraciones detecta un cambio **preexistente** pendiente
en `fonar.PagoAplicacion.tipo`. Este módulo no modifica ese modelo ni genera su
migración. La comprobación de migraciones del módulo `presupuesto` debe pasar.

## Instalación en Railway, después de revisar y aprobar el cambio

1. Tener un respaldo recuperable de la base de datos y probar primero en un
   entorno de ensayo con PostgreSQL y dos socios más un administrador.
   Configurar y verificar `DATABASE_URL` en las variables del servicio de Railway.
   La conexión antes escrita en el código se eliminó: el arranque ahora exige
   esa variable. Rotar la credencial previamente expuesta; eliminarla del archivo
   actual no la elimina del historial de Git. No copiar secretos a este documento.
2. Integrar la rama revisada a la rama de despliegue. La rama propuesta no se
   fusiona ni despliega automáticamente por este trabajo.
3. En el proceso de despliegue de Railway, ejecutar antes de servir la nueva
   versión: `python manage.py migrate --noinput`. El `Procfile` actual solo
   inicia Gunicorn y no ejecuta migraciones.
4. Verificar la creación de las cuatro tablas `presupuesto_*`, iniciar sesión
   como socio y completar concepto → presupuesto → movimiento → resumen.
5. Confirmar que otro socio no ve el registro y que el administrador recibe 403
   al abrir su URL. Validar también los formularios desde un celular.

La migración agrega únicamente las tablas del módulo. No modifica los importes
ni las tablas de aportes, pagos, préstamos o balance del fondo. Para retirar
temporalmente la función, se puede revertir el código conservando las tablas;
no revertir la migración en producción sin respaldo porque borraría los
presupuestos registrados.

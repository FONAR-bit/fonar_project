# Presupuesto personal

El socio dispone de `/mi-presupuesto/`. Cada cuenta comienza sin conceptos,
deudas ni movimientos. No se importan los datos personales del Excel de referencia.

## Uso

1. Crear conceptos propios de ingreso, gasto, ahorro o impuesto.
2. En **Planificación**, registrar importes COP o USD por concepto, año y mes.
   Para USD indicar la TRM presupuestada (COP por dólar). El importe original y
   esa TRM se conservan; el resumen usa su equivalente COP. Guardar nuevamente un
   período reemplaza su importe. La casilla de repetición reemplaza los meses
   restantes del mismo año, incluyendo el mes seleccionado.
3. Seleccionar año y mes. La tabla principal muestra todos los conceptos activos,
   el presupuesto del período y el total ejecutado ya alimentado. Escribir el
   valor total del mes en cada fila y pulsar **Guardar mes**. Guardar otra vez
   reemplaza el importe; no lo acumula. Vaciar un valor lo establece en cero.
4. Los ingresos admiten descuentos en moneda original; USD se convierte mediante
   COP/USD y COP usa tasa 1. El detalle de cada fila permite seleccionar deuda,
   nota y descuentos. La TRM de ejecución se edita directamente en una columna
   visible junto a la moneda. Al cambiar de COP a USD se exige ingresar la TRM,
   evitando una conversión accidental 1 a 1. La diferencia se previsualiza mientras se edita; los indicadores
   y saldos muestran los datos guardados hasta guardar de nuevo el mes.
5. Para deudas, registrar primero saldo inicial de capital y fecha en COP.
   En la tabla mensual seleccionar la deuda y registrar valor = capital + intereses
   con un concepto de gasto COP. Solo el capital reduce la deuda. La columna de
   saldo al mes incluye abonos hasta el último día del mes; la sección de deudas
   y la tarjeta superior muestran el saldo actual de todos los períodos.
6. Conceptos, deudas y planificación están en pantallas propias, accesibles
   desde la navegación de Mi presupuesto. La página principal muestra únicamente
   indicadores, tabla mensual o resumen anual.
7. Todo el año presenta el resumen de consulta; seleccionar un mes para editar.
   El presupuesto se ajusta con el botón de planificación. Sus valores pueden
   eliminarse desde la pantalla de Planificación, que permite editar importe, moneda y TRM.

Los conceptos usados no pueden cambiar de tipo ni eliminarse. Pueden desactivarse
conservando el historial: no aparecen como filas editables, pero sus valores
siguen contando en los resúmenes. Las deudas con historial no pueden eliminarse.

### Compatibilidad con lo ya alimentado

La migración `0002_ejecucionmensual` agrega una tabla con restricción única de
concepto, año y mes; no borra ni modifica los movimientos anteriores. Mientras
no exista un valor mensual, se toma el total de los registros anteriores del
mismo concepto y período. Al editarlo, el nuevo total tiene prioridad en resúmenes
**y** abonos a capital, sin duplicar los registros anteriores. Los datos de otros
meses, años y socios permanecen independientes.

Si un registro anterior contiene varios movimientos sin deuda, se presenta el
total consolidado en COP. Si contiene movimientos de la misma deuda, se suman
capital e intereses. Si un concepto contiene varias deudas distintas en el mismo
mes, su total se conserva en consulta para no reasignar capital de forma ambigua;
para los meses siguientes deben usarse conceptos separados por deuda.

El guardado valida todas las filas antes de escribir y comprueba conjuntamente
los abonos de deudas compartidas. Una fila inválida impide guardar todo el lote.
Una revisión de los datos impide sobrescribir silenciosamente cambios realizados
por otra pestaña. Ante un conflicto se debe recargar el mes.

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

Validación de esta entrega: 32 pruebas automáticas, incluidos precarga mensual,
reemplazo, cero, doble guardado, aislamiento, moneda, conservación del historial,
validación conjunta de deuda, conflictos entre pestañas, moneda/TRM del
presupuesto, conversión COP, repetición y aislamiento de las nuevas pantallas. Pendiente: inspección visual en navegador de escritorio y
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
   fusiona con producción por este trabajo. El entorno Pruebas está conectado
   a la rama y puede desplegar automáticamente sus nuevos commits.
3. En el proceso de despliegue de Railway, ejecutar antes de servir la nueva
   versión: `python manage.py migrate --noinput`. El `Procfile` actual solo
   inicia Gunicorn y no ejecuta migraciones.
4. Verificar las migraciones del módulo, incluidas `0002_ejecucionmensual` y `0003_presupuestomensual_moneda_and_more`; iniciar
   sesión como socio y completar concepto → presupuesto → tabla mensual → resumen.
5. Confirmar que otro socio no ve el registro y que el administrador recibe 403
   al abrir su URL. Validar también los formularios desde un celular.

La migración agrega únicamente las tablas del módulo. No modifica los importes
ni las tablas de aportes, pagos, préstamos o balance del fondo. Para retirar
temporalmente la función, se puede revertir el código conservando las tablas;
no revertir la migración en producción sin respaldo porque borraría los
presupuestos registrados.

La migración 0003 agrega moneda y TRM al presupuesto. Los importes anteriores
conservan su valor original como COP con tasa 1. La TRM presupuestada se mantiene
separada de la TRM ejecutada: la variación del cambio también se refleja en la
comparación COP. Una fila aún sin ejecutar toma como sugerencia la moneda y TRM
del presupuesto; al guardar, se conserva la tasa de ejecución elegida.

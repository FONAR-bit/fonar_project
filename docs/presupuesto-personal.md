# Presupuesto personal

El socio dispone de `/mi-presupuesto/`. Cada cuenta comienza sin conceptos,
valores ni saldos mensuales. No se importan los datos personales del Excel de referencia.

## Uso

1. En **Detalle 2**, crear categorías propias (Créditos bancarios, Seguridad
   social, Servicios públicos, etc.) y marcar cuáles **suman a deudas de capital**.
   En **Conceptos**, crear los conceptos de ingreso, gasto, ahorro o impuesto y
   asignarles una de esas categorías. Solo conceptos de gasto con una categoría
   marcada participan en los KPI de deuda; los demás saldos se conservan, sin
   sumarse a dichos KPI. La clasificación es actual y se aplica también al historial.
2. En **Planificación**, elegir año y mes y diligenciar una tabla con todos los
   conceptos activos y los inactivos que tengan presupuesto o reales en ese año.
   Cada fila permite importe, moneda COP/USD y TRM presupuestada. Guardar cambia
   solo el mes seleccionado. Para copiar, marcar las filas en **Copiar**, activar
   **¿Ajustar también los meses siguientes?** y confirmar la pregunta al guardar.
   Se reemplazan importe, moneda y TRM de esas filas desde el mes elegido hasta
   diciembre del mismo año. Las filas no seleccionadas que se hayan editado se
   guardan solo en el mes elegido. No se modifican meses previos ni reales.
   La copia funciona incluso si el valor de origen no cambió. La vista anual
   permite abrir cualquier celda/mes, incluidos los anteriores, para corregirlo.
3. Seleccionar año y mes. La tabla principal muestra todos los conceptos activos,
   el presupuesto del período y el total ejecutado ya alimentado. Escribir el
   valor total del mes en cada fila y pulsar **Guardar mes**. Guardar otra vez
   reemplaza el importe; no lo acumula. Vaciar un valor lo establece en cero.
4. Los ingresos admiten descuentos en moneda original; USD se convierte mediante
   COP/USD y COP usa tasa 1. El detalle de cada fila permite registrar nota y descuentos. La TRM de ejecución se edita directamente en una columna
   visible junto a la moneda. Al cambiar de COP a USD se exige ingresar la TRM,
   evitando una conversión accidental 1 a 1. La diferencia se previsualiza mientras se edita; los indicadores
   y saldos muestran los datos guardados hasta guardar de nuevo el mes.
5. En los conceptos de gasto, ingresar **Saldo al mes COP** manualmente. Es el
   saldo de deuda declarado para ese concepto y mes. Vacío significa sin informar;
   cero significa deuda pagada. Capital e intereses son informativos, no requieren
   crear una deuda aparte y no recalculan automáticamente ese saldo ni generan
   salidas adicionales.
6. La tarjeta **Deuda de capital actual** suma los saldos de categorías marcadas
   como deuda (y del concepto filtrado, si se elige uno), declarados en el mes
   cronológicamente más reciente con al menos un saldo informado, de todos los
   años del socio, e indica ese período. No suma varios meses ni arrastra saldos
   de conceptos de meses anteriores a esa foto. Guardar solo ingresos o gastos
   en un mes sin saldos no cambia la última foto de deuda. Para una foto completa,
   diligenciar en ese mes todos los conceptos con deuda. Cambiar el filtro de
   consulta no cambia esa tarjeta; las filas sí muestran el saldo de su mes.
   La sección Deudas se retiró de la navegación y su URL de lista redirige al
   resumen. Los datos de la configuración anterior se conservan sin usarlos como
   fuente de la tarjeta ni trasladarlos automáticamente a los saldos manuales.
7. Todo el año presenta el resumen de consulta; seleccionar un mes para editar.
   El presupuesto se ajusta con el botón de planificación. Sus valores pueden
   eliminarse desde la pantalla de Planificación, que permite editar importe, moneda y TRM.

Los conceptos usados no pueden cambiar de tipo ni eliminarse. Pueden desactivarse
conservando el historial: cuando tengan presupuesto o reales de un año, siguen
visibles y editables durante todos los meses de ese año, tanto en planificación
como en la tabla principal. Un inactivo sin registros del año no se muestra. Las deudas con historial no pueden eliminarse.

### Compatibilidad con lo ya alimentado

La migración `0002_ejecucionmensual` agrega una tabla con restricción única de
concepto, año y mes; no borra ni modifica los movimientos anteriores. Mientras
no exista un valor mensual, se toma el total de los registros anteriores del
mismo concepto y período. Al editarlo, el nuevo total tiene prioridad en resúmenes
**y** abonos a capital, sin duplicar los registros anteriores. Los datos de otros
meses, años y socios permanecen independientes.

Los registros anteriores se consolidan en COP por concepto/mes, incluyendo sus
capitales e intereses informativos; no se borran ni se suman otra vez al guardar
un nuevo total mensual. La migración 0004 agrega un saldo nullable, inicialmente
vacío para los registros existentes. Los saldos de la configuración histórica
no se convierten automáticamente: el socio declara el saldo que corresponde.

El guardado valida todas las filas antes de escribir. Una fila inválida impide
guardar todo el lote. Una revisión de los datos impide sobrescribir silenciosamente
cambios realizados por otra pestaña; ante un conflicto se debe recargar el mes.

La tabla alterna filas gris suave y blanco. La diferencia COP es verde cuando
el gasto está por debajo del presupuesto o el ingreso por encima; es roja en el
caso inverso y neutra cuando los importes son iguales. Ahorros e impuestos siguen
el criterio de salida. El color cambia también durante la edición.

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
transacciones y bloqueo del usuario en PostgreSQL para serializar guardados; SQLite
no verifica el comportamiento de esos bloqueos concurrentes.

Validación de esta entrega: 54 pruebas automáticas, incluidos precarga mensual,
reemplazo, cero, doble guardado, aislamiento, moneda, conservación del historial,
saldos manuales (cero/vacío/último mes/año), categorías privadas y su clasificación,
filtro de KPI por concepto, análisis histórico y migración de saldos existentes,
colores, conflictos entre pestañas, moneda/TRM del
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
4. Verificar las migraciones del módulo, incluidas `0002_ejecucionmensual` , `0003_presupuestomensual_moneda_and_more` , `0004_ejecucionmensual_saldo_deuda`, `0005_detalleconcepto_concepto_detalle_and_more` y `0006_clasificar_saldos_existentes`; iniciar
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

## Filtro de KPI y análisis de deuda

El selector **Concepto** filtra ingresos, salidas, presupuesto, diferencias, tabla
mensual y análisis de deuda. Incluye conceptos inactivos para consultar su
historial. Solo acepta conceptos propios; un identificador ajeno devuelve 404.
Al guardar con filtro solo se edita la fila seleccionada, conservando las otras.
La revisión del formulario también detecta cambios en la clasificación Detalle 2.

El bloque **Deuda de capital por concepto** usa el mes/año consultado y las mismas
categorías marcadas. Presenta barras con una tabla exacta en COP, saldo del mes
anterior y cambio de capital. Enero compara con diciembre del año anterior.
Los botones mes anterior/siguiente conservan el filtro de concepto. Una reducción
de capital aparece en verde; un aumento, en rojo. Sin saldos informados no se
calcula el cambio ni se arrastran datos de meses anteriores. La evolución anual
muestra doce meses, con la cantidad de conceptos informados para advertir fotos
parciales. El modo anual muestra las barras del último mes informado del año.

Las migraciones 0005/0006 añaden las categorías y asignan automáticamente una
categoría propia **Deudas de capital** (marcada) a los conceptos de gasto con
saldos previamente diligenciados y sin categoría. No alteran los saldos ni
reasignan conceptos que ya tengan categoría. Así se conservan los KPI anteriores;
el socio puede después renombrar la categoría o reclasificar cada concepto.
Las categorías asignadas no se eliminan hasta reasignar sus conceptos. Nada se
registra en Django Admin ni se comparte con otros socios.

## Planificación en tabla y protección del historial

Las celdas vacías sin presupuesto no crean registros; cero sí es un importe
válido. Para quitar un presupuesto existente se utiliza **Eliminar**: si tiene
una ejecución mensual (incluso cero) o un movimiento anterior del mismo
concepto/período, se bloquea la eliminación tanto por GET como por POST. Los
importes con reales pueden editarse; los reales no cambian. Los conceptos con
historial están protegidos por sus relaciones y en la lista se ofrece desactivar.

La planificación valida todo el lote antes de guardar, exige presencia de todas
las filas mostradas, controla revisión entre pestañas y serializa guardados por
usuario. Se verifica importe y TRM de cada fila; una inválida no guarda nada.
Copiar requiere filas seleccionadas con importe y la opción de repetición.
La confirmación visual no inicia la copia si el socio cancela. Diciembre nunca
se replica al año siguiente. Esta mejora no requiere nuevas migraciones.

La vista anual de planificación incluye una columna **Total** por concepto: suma
los doce meses en COP, con la TRM de cada mes USD. Si hay presupuestos USD, muestra
también su subtotal original en dólares. No suma cantidades de monedas distintas
como si fueran equivalentes. Sin meses presupuestados muestra Sin presupuesto.


### Tipos propios
Cada socio administra sus tipos en **Tipos**, con nombre y dirección de dinero (ingreso/salida), y los asigna desde Conceptos. Las migraciones 0007 y 0008 conservan los tipos existentes como opciones privadas de cada propietario. Los cálculos, colores, descuentos y deuda usan la dirección del tipo; no su nombre. Se puede renombrar un tipo usado; con datos reales se bloquea cambiar su dirección para preservar el historial. Los tipos con conceptos asociados no se eliminan. Los cambios de configuración invalidan tablas abiertas para evitar guardar con una clasificación desactualizada.


### Copiar presupuesto a un período elegido
En Planificación mensual, marca las filas en «Copiar» (la casilla del encabezado selecciona todas) y abre «Copiar presupuesto a…». Elige año y mes de destino, anterior o posterior, confirma el reemplazo y pulsa el botón de copia. Se copian los importes visibles con su moneda y TRM; no se guardan cambios en el mes de origen. Solo se reemplazan presupuestos de las filas seleccionadas, conservando otros conceptos y los datos reales del destino. Se permite copiar cero y conceptos inactivos con historial. Se rechazan campos vacíos seleccionados, el mismo mes de origen, períodos fuera de 2000–2100 y tablas desactualizadas. La copia es atómica y se restringe al propietario.

# views.py

from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from dashboard.views.mixins import StaffRequiredMixin
from django.db.models import Sum, Min, Max, Count
from django.utils import timezone
from django.utils.timezone import now
from django.shortcuts import redirect
from django.http import HttpResponse
from decimal import Decimal

from fonar.models import Usuario, Aporte, Prestamo, PagoAplicacion, FondoBalance

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Table,
    TableStyle,
    Spacer,
    Image,
    PageBreak
)
from reportlab.lib.styles import getSampleStyleSheet

from django.conf import settings
import os


# ================================================================
# 🧩 Vista del Dashboard
# ================================================================
class DashboardHomeView(LoginRequiredMixin, StaffRequiredMixin, TemplateView):
    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        año_actual = self.request.GET.get("year")
        try:
            año_actual = int(año_actual)
        except (TypeError, ValueError):
            año_actual = timezone.now().year

        hoy = timezone.now().date()

        total_aportes_general = (
            Aporte.objects.filter(fecha_aporte__year=año_actual)
            .aggregate(total=Sum("monto"))["total"] or Decimal("0")
        )

        fecha_inicio_fondo = (
            Aporte.objects.filter(fecha_aporte__year=año_actual)
            .aggregate(fecha=Min("fecha_aporte"))["fecha"] or hoy
        )
        dias_fondo = max((hoy - fecha_inicio_fondo).days, 1)

        fecha_ultimo_aporte_general = (
            Aporte.objects.filter(fecha_aporte__year=año_actual)
            .aggregate(fecha=Max("fecha_aporte"))["fecha"]
        )

        total_intereses_general = (
            PagoAplicacion.objects.filter(
                tipo="prestamo",
                cuota__fecha_vencimiento__year=año_actual,
                pago__validado=True,
            ).aggregate(total=Sum("interes"))["total"] or Decimal("0")
        )

        # ============================================================
        # ✅ NUEVO: Pre-cálculos para Otros Aportes (Viaje/Actividad/Admin APP)
        # ============================================================

        # 1) Aportes Viaje (sumatoria por usuario)
        aportes_viaje_qs = (
            PagoAplicacion.objects.filter(
                tipo="aporte_viaje",
                pago__validado=True,
                pago__fecha__year=año_actual,
                pago__usuario__tipo_usuario="asociado",
            )
            .values("pago__usuario")
            .annotate(total=Sum("monto_aplicado"))
        )
        aportes_viaje_map = {
            row["pago__usuario"]: (row["total"] or Decimal("0"))
            for row in aportes_viaje_qs
        }

        # 2) Recaudo Actividad (total y participantes para repartir en partes iguales)
        actividad_qs = PagoAplicacion.objects.filter(
            tipo="actividad_recaudo",
            pago__validado=True,
            pago__fecha__year=año_actual,
            pago__usuario__tipo_usuario="asociado",
        )

        total_recaudo_actividad = (
            actividad_qs.aggregate(total=Sum("monto_aplicado"))["total"] or Decimal("0")
        )

        participantes_actividad_ids = list(
            actividad_qs.values_list("pago__usuario", flat=True).distinct()
        )
        cantidad_participantes_actividad = len(participantes_actividad_ids)

        reparto_actividad_por_persona = (
            (total_recaudo_actividad / Decimal(cantidad_participantes_actividad))
            if cantidad_participantes_actividad > 0
            else Decimal("0")
        )

        # 3) Administración APP (sumatoria por usuario para columna + total general)
        admin_app_qs = PagoAplicacion.objects.filter(
            tipo="admin_app",
            pago__validado=True,
            pago__fecha__year=año_actual,
            pago__usuario__tipo_usuario="asociado",
        ).select_related("pago", "pago__usuario")

        admin_app_total = (
            admin_app_qs.aggregate(total=Sum("monto_aplicado"))["total"] or Decimal("0")
        )

        admin_app_map_qs = (
            PagoAplicacion.objects.filter(
                tipo="admin_app",
                pago__validado=True,
                pago__fecha__year=año_actual,
                pago__usuario__tipo_usuario="asociado",
            )
            .values("pago__usuario")
            .annotate(total=Sum("monto_aplicado"))
        )
        admin_app_map = {
            row["pago__usuario"]: (row["total"] or Decimal("0"))
            for row in admin_app_map_qs
        }

        # (Dejo este resumen por si lo usas después, aunque ya no irá en el template)
        admin_app_resumen = admin_app_qs.values("pago__usuario").annotate(
            total=Sum("monto_aplicado"),
            movimientos=Count("id"),
            ultima_fecha=Max("pago__fecha"),
        )

        admin_app_participantes = admin_app_resumen.count()
        admin_app_promedio = (
            (admin_app_total / Decimal(admin_app_participantes))
            if admin_app_participantes > 0
            else Decimal("0")
        )

        usuarios_lookup = {
            u.id: u for u in Usuario.objects.filter(tipo_usuario="asociado")
        }

        admin_app_data = []
        for row in admin_app_resumen:
            uid = row["pago__usuario"]
            uobj = usuarios_lookup.get(uid)
            nombre = (f"{uobj.first_name} {uobj.last_name}".strip() if uobj else str(uid))
            admin_app_data.append({
                "usuario": nombre,
                "usuario_id": uid,
                "total": row["total"] or Decimal("0"),
                "movimientos": row["movimientos"] or 0,
                "ultima_fecha": row["ultima_fecha"],
            })

        # ============================================================
        # Construcción de tabla principal
        # ============================================================
        usuarios_data = []

        for usuario in Usuario.objects.filter(tipo_usuario="asociado"):
            primer_aporte = Aporte.objects.filter(
                usuario=usuario, fecha_aporte__year=año_actual
            ).aggregate(fecha=Min("fecha_aporte"))["fecha"]

            total_aportes = Aporte.objects.filter(
                usuario=usuario, fecha_aporte__year=año_actual
            ).aggregate(total=Sum("monto"))["total"] or Decimal("0")

            ultimo_aporte = Aporte.objects.filter(
                usuario=usuario, fecha_aporte__year=año_actual
            ).aggregate(fecha=Max("fecha_aporte"))["fecha"]

            intereses_pagados = (
                PagoAplicacion.objects.filter(
                    prestamo__usuario=usuario,
                    pago__validado=True,
                    cuota__fecha_vencimiento__year=año_actual,
                ).aggregate(total=Sum("interes"))["total"] or Decimal("0")
            )

            capital_pendiente = sum(
                p.capital_pendiente
                for p in Prestamo.objects.filter(
                    usuario=usuario, fecha_desembolso__year=año_actual
                )
            )

            participacion = (total_aportes / total_aportes_general * 100) if total_aportes_general > 0 else 0
            dias_vinculacion = (hoy - primer_aporte).days if primer_aporte else 0

            intereses_ganados = Decimal("0")
            if total_aportes > 0 and total_intereses_general > 0 and primer_aporte:
                intereses_ganados = (
                    total_intereses_general
                    * (total_aportes / total_aportes_general)
                    * (Decimal(dias_vinculacion) / Decimal(dias_fondo))
                )

            moroso = ultimo_aporte < fecha_ultimo_aporte_general if fecha_ultimo_aporte_general and ultimo_aporte else False

            # ============================================================
            # ✅ NUEVO: valores para columnas adicionales en dashboard
            # ============================================================
            total_aportes_viaje = aportes_viaje_map.get(usuario.id, Decimal("0"))

            recaudo_actividad = (
                reparto_actividad_por_persona
                if usuario.id in participantes_actividad_ids
                else Decimal("0")
            )

            admin_app_pagado = admin_app_map.get(usuario.id, Decimal("0"))

            # ============================================================
            # ✅ Pago administración solo sobre intereses (igual que antes)
            # ============================================================
            pago_admin = intereses_ganados * Decimal("0.10")
            intereses_neto = intereses_ganados - pago_admin

            # ============================================================
            # ✅ AJUSTE 2: Total a pagar incluye Viaje + Actividad (NO Admin APP)
            # ============================================================
            total_pagar = total_aportes + intereses_neto + total_aportes_viaje + recaudo_actividad

            # ============================================================
            # ✅ AJUSTE 3: Rentabilidad incluye Intereses + Recaudo Actividad
            # ============================================================
            rentabilidad = (
                ((intereses_ganados + recaudo_actividad) / total_aportes) * 100
            ) if total_aportes > 0 else 0

            usuarios_data.append({
                "nombre": f"{usuario.first_name} {usuario.last_name}".strip(),
                "email": usuario.email,
                "estado_usuario": "Activo" if usuario.is_active else "Inactivo",
                "fecha_ingreso": primer_aporte,

                "total_aportes": total_aportes,
                "total_aportes_viaje": total_aportes_viaje,

                "intereses_pagados": intereses_pagados,
                "capital_pendiente": capital_pendiente,
                "participacion": participacion,
                "dias_vinculacion": dias_vinculacion,

                "intereses_ganados": intereses_ganados,
                "recaudo_actividad": recaudo_actividad,

                "rentabilidad": rentabilidad,
                "ultimo_aporte": ultimo_aporte,
                "estado_mora": "Moroso" if moroso else "Al día",

                "pago_admin": pago_admin,
                "intereses_neto": intereses_neto,
                "total_pagar": total_pagar,

                # ✅ Columna nueva final
                "admin_app_pagado": admin_app_pagado,
            })

        total_intereses_pagados_terceros = PagoAplicacion.objects.filter(
            prestamo__usuario__tipo_usuario="tercero",
            pago__validado=True,
            cuota__fecha_vencimiento__year=año_actual,
        ).aggregate(total=Sum("interes"))["total"] or Decimal("0")

        capital_pendiente_terceros = sum(
            p.capital_pendiente
            for p in Prestamo.objects.filter(
                usuario__tipo_usuario="tercero", fecha_desembolso__year=año_actual
            )
        )

        if total_intereses_pagados_terceros > 0 or capital_pendiente_terceros > 0:
            usuarios_data.append({
                "nombre": "Terceros",
                "email": "-",
                "estado_usuario": "-",
                "fecha_ingreso": None,

                "total_aportes": Decimal("0"),
                "total_aportes_viaje": Decimal("0"),

                "intereses_pagados": total_intereses_pagados_terceros,
                "capital_pendiente": capital_pendiente_terceros,
                "participacion": 0,
                "dias_vinculacion": 0,

                "intereses_ganados": Decimal("0"),
                "recaudo_actividad": Decimal("0"),

                "rentabilidad": 0,
                "ultimo_aporte": None,
                "estado_mora": "-",

                "pago_admin": Decimal("0"),
                "intereses_neto": Decimal("0"),
                "total_pagar": Decimal("0"),

                "admin_app_pagado": Decimal("0"),
            })

        totales = {
            "total_aportes": sum(u["total_aportes"] for u in usuarios_data),
            "total_aportes_viaje": sum(u.get("total_aportes_viaje", 0) for u in usuarios_data),

            "intereses_pagados": sum(u["intereses_pagados"] for u in usuarios_data),
            "capital_pendiente": sum(u["capital_pendiente"] for u in usuarios_data),

            "intereses_ganados": sum(u["intereses_ganados"] for u in usuarios_data),

            # Total recaudado (actividad)
            "total_recaudo_actividad": total_recaudo_actividad,

            "pago_admin": sum(u["pago_admin"] for u in usuarios_data),
            "intereses_neto": sum(u["intereses_neto"] for u in usuarios_data),

            # ✅ Ya incluye viaje + actividad (por usuario)
            "total_pagar": sum(u["total_pagar"] for u in usuarios_data),

            # ✅ Administración APP como columna
            "admin_app_pagado": sum(u.get("admin_app_pagado", 0) for u in usuarios_data),

            "admin_app_total": admin_app_total,
        }

        # ============================================================
        # ✅ AJUSTE 1: Total en el fondo incluye Viaje + Actividad + Admin APP
        # ============================================================
        total_en_fondo = (
            totales["total_aportes"]
            + totales.get("total_aportes_viaje", Decimal("0"))
            + totales.get("total_recaudo_actividad", Decimal("0"))
            + totales.get("admin_app_pagado", Decimal("0"))
            + totales["intereses_pagados"]
            - totales["capital_pendiente"]
        )

        balance, _ = FondoBalance.objects.get_or_create(año=año_actual)

        primer_aporte_global = Aporte.objects.aggregate(fecha=Min("fecha_aporte"))["fecha"]
        primer_prestamo = Prestamo.objects.aggregate(fecha=Min("fecha_desembolso"))["fecha"]

        año_min = min(
            año_actual,
            primer_aporte_global.year if primer_aporte_global else año_actual,
            primer_prestamo.year if primer_prestamo else año_actual,
        )
        años_disponibles = list(range(año_min, timezone.now().year + 1))

        context.update({
            "usuarios_data": usuarios_data,
            "año_actual": año_actual,
            "totales": totales,
            "años_disponibles": años_disponibles,
            "total_en_fondo": total_en_fondo,
            "balance": balance,

            "total_recaudo_actividad": total_recaudo_actividad,
            "cantidad_participantes_actividad": cantidad_participantes_actividad,
            "reparto_actividad_por_persona": reparto_actividad_por_persona,

            "admin_app_data": admin_app_data,
            "admin_app_total": admin_app_total,
            "admin_app_participantes": admin_app_participantes,
            "admin_app_promedio": admin_app_promedio,
        })
        return context

    def post(self, request, *args, **kwargs):
        año_actual = request.GET.get("year")
        try:
            año_actual = int(año_actual)
        except (TypeError, ValueError):
            año_actual = timezone.now().year

        balance, _ = FondoBalance.objects.get_or_create(año=año_actual)

        # ✅ Guardado seguro como Decimal (no strings)
        balance.nequi = Decimal(request.POST.get("nequi") or "0")
        balance.efectivo = Decimal(request.POST.get("efectivo") or "0")
        balance.daviplata = Decimal(request.POST.get("daviplata") or "0")

        balance.comentarios = request.POST.get("comentarios")
        balance.save()

        return redirect(f"{request.path}?year={año_actual}")


# ================================================================
# 📄 Función para generar PDF de entrega de fondo
# ================================================================
def entregar_fondo_pdf(request):
    from xml.sax.saxutils import escape
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import KeepInFrame

    from django.contrib.staticfiles import finders
    from reportlab.lib.utils import ImageReader
    from reportlab.lib.styles import ParagraphStyle

    try:
        año_actual = int(request.GET.get("year"))
    except (TypeError, ValueError):
        año_actual = timezone.now().year

    hoy = timezone.localdate()

    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="entrega_fondo_{año_actual}.pdf"'
    )

    # ============================================================
    # Localización de imágenes
    # ============================================================
    def buscar_imagen(nombre):
        ruta_relativa = f"images/{nombre}"

        # Carpetas de archivos estáticos configuradas en Django.
        encontrada = finders.find(ruta_relativa)
        if encontrada and os.path.isfile(encontrada):
            return encontrada

        # Carpeta static del proyecto.
        ruta = os.path.join(
            settings.BASE_DIR,
            "static",
            "images",
            nombre,
        )
        if os.path.isfile(ruta):
            return ruta

        # Archivos recopilados por collectstatic.
        if settings.STATIC_ROOT:
            ruta = os.path.join(
                settings.STATIC_ROOT,
                "images",
                nombre,
            )
            if os.path.isfile(ruta):
                return ruta

        return None

    logo_path = buscar_imagen("logo.png")
    navidad_path = buscar_imagen("navidad.png")

    # ============================================================
    # Colores y documento
    # ============================================================
    rojo = colors.HexColor("#981B24")
    verde = colors.HexColor("#214D3B")
    dorado = colors.HexColor("#B18A45")

    doc = SimpleDocTemplate(
        response,
        pagesize=letter,
        rightMargin=4.4 * cm,
        leftMargin=4.4 * cm,
        topMargin=7.6 * cm,
        bottomMargin=8.0 * cm,
    )

    styles = getSampleStyleSheet()

    titulo_style = ParagraphStyle(
        "TituloEntrega",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        alignment=1,
        textColor=verde,
        spaceAfter=5,
    )

    texto_style = ParagraphStyle(
        "DatosEntrega",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#252525"),
    )

    subtitulo_style = ParagraphStyle(
        "PeriodoEntrega",
        parent=texto_style,
        alignment=1,
        textColor=rojo,
        spaceAfter=9,
    )

    def moneda(valor):
        return "$" + format(valor, ",.0f").replace(",", ".")

    # ============================================================
    # Fondo navideño y mensaje inferior
    # ============================================================
    def decorar_pagina(pdf_canvas, documento):
        ancho, alto = letter

        pdf_canvas.saveState()

        # Color de la hoja; no hay panel detrás de los datos.
        pdf_canvas.setFillColor(colors.HexColor("#FAF7F0"))
        pdf_canvas.rect(0, 0, ancho, alto, fill=1, stroke=0)

        if navidad_path:
            imagen = ImageReader(navidad_path)
            ancho_img, alto_img = imagen.getSize()

            # Encaja la imagen completa en carta, sin deformarla ni recortar adornos.
            escala = min(
                ancho / ancho_img,
                alto / alto_img,
            )

            ancho_final = ancho_img * escala
            alto_final = alto_img * escala

            pdf_canvas.drawImage(
                imagen,
                (ancho - ancho_final) / 2,
                (alto - alto_final) / 2,
                width=ancho_final,
                height=alto_final,
                mask="auto",
            )

        # Sin panel blanco ni recuadro detrás del mensaje.
        pdf_canvas.setFillColor(verde)
        pdf_canvas.setFont("Helvetica-Bold", 10)

        pdf_canvas.drawCentredString(
            ancho / 2,
            7.7 * cm,
            f"FONAR te desea un muy feliz año {año_actual}",
        )

        pdf_canvas.drawCentredString(
            ancho / 2,
            7.15 * cm,
            f"y un muy próspero año {año_actual + 1}",
        )

        pdf_canvas.restoreState()

    # ============================================================
    # Cálculos generales: misma fórmula del dashboard
    # ============================================================
    total_aportes_general = (
        Aporte.objects.filter(
            fecha_aporte__year=año_actual
        ).aggregate(total=Sum("monto"))["total"]
        or Decimal("0")
    )

    total_intereses_general = (
        PagoAplicacion.objects.filter(
            tipo="prestamo",
            cuota__fecha_vencimiento__year=año_actual,
            pago__validado=True,
        ).aggregate(total=Sum("interes"))["total"]
        or Decimal("0")
    )

    fecha_inicio_fondo = (
        Aporte.objects.filter(
            fecha_aporte__year=año_actual
        ).aggregate(fecha=Min("fecha_aporte"))["fecha"]
        or hoy
    )

    dias_fondo = max(
        (hoy - fecha_inicio_fondo).days,
        1,
    )

    # ============================================================
    # Aportes del viaje por asociado
    # ============================================================
    aportes_viaje_qs = (
        PagoAplicacion.objects.filter(
            tipo="aporte_viaje",
            pago__validado=True,
            pago__fecha__year=año_actual,
            pago__usuario__tipo_usuario="asociado",
        )
        .values("pago__usuario")
        .annotate(total=Sum("monto_aplicado"))
    )

    aportes_viaje_map = {
        fila["pago__usuario"]: (
            fila["total"] or Decimal("0")
        )
        for fila in aportes_viaje_qs
    }

    # ============================================================
    # Una hoja por asociado
    # ============================================================
    elements = []
    primera_hoja = True
    contenido_hoja = []

    usuarios = Usuario.objects.filter(
        tipo_usuario="asociado"
    ).order_by(
        "first_name",
        "last_name",
        "pk",
    )

    for usuario in usuarios:
        aportes = Aporte.objects.filter(
            usuario=usuario,
            fecha_aporte__year=año_actual,
        ).aggregate(
            total=Sum("monto"),
            primera_fecha=Min("fecha_aporte"),
        )

        total_aportes = (
            aportes["total"] or Decimal("0")
        )
        primer_aporte = aportes["primera_fecha"]

        total_viaje = aportes_viaje_map.get(
            usuario.pk,
            Decimal("0"),
        )

        if total_aportes <= 0 and total_viaje <= 0:
            continue

        dias_vinculacion = (
            (hoy - primer_aporte).days
            if primer_aporte
            else 0
        )

        intereses_ganados = Decimal("0")

        if (
            total_aportes > 0
            and total_aportes_general > 0
            and total_intereses_general > 0
            and primer_aporte
        ):
            intereses_ganados = (
                total_intereses_general
                * (total_aportes / total_aportes_general)
                * (
                    Decimal(dias_vinculacion)
                    / Decimal(dias_fondo)
                )
            )

        # Conserva el descuento de administración del 10 %.
        pago_admin = (
            intereses_ganados * Decimal("0.10")
        )
        intereses_neto = (
            intereses_ganados - pago_admin
        )

        subtotal = total_aportes + intereses_neto
        total_entregar = subtotal + total_viaje

        # Salto solo entre asociados, sin página vacía al final.
        if not primera_hoja:
            elements.append(KeepInFrame(doc.width, doc.height - 14, contenido_hoja, mode="shrink", hAlign="CENTER", vAlign="TOP"))
            elements.append(PageBreak())

        contenido_hoja = []

        primera_hoja = False

        # ========================================================
        # Logo
        # ========================================================
        if logo_path:
            ancho_logo, alto_logo = ImageReader(
                logo_path
            ).getSize()

            escala_logo = min(
                (7 * cm) / ancho_logo,
                (1.5 * cm) / alto_logo,
            )

            logo = Image(
                logo_path,
                width=ancho_logo * escala_logo,
                height=alto_logo * escala_logo,
            )

            logo.hAlign = "CENTER"

            contenido_hoja.append(logo)
            contenido_hoja.append(
                Spacer(1, 0.15 * cm)
            )

        contenido_hoja.append(
            Paragraph(
                "Entrega de Fondo",
                titulo_style,
            )
        )

        contenido_hoja.append(
            Paragraph(
                f"Resumen de ahorro · {año_actual}",
                subtitulo_style,
            )
        )

        # ========================================================
        # Datos del asociado, sin fondos de color
        # ========================================================
        nombre = (
            f"{usuario.first_name} "
            f"{usuario.last_name}"
        ).strip() or usuario.get_username()

        datos = [
            [
                Paragraph(
                    "<b>Socio</b>",
                    texto_style,
                ),
                Paragraph(
                    escape(nombre),
                    texto_style,
                ),
            ],
            [
                Paragraph(
                    "<b>Correo</b>",
                    texto_style,
                ),
                Paragraph(
                    escape(usuario.email or "-"),
                    texto_style,
                ),
            ],
            [
                Paragraph(
                    "<b>Fecha</b>",
                    texto_style,
                ),
                Paragraph(
                    hoy.strftime("%d/%m/%Y"),
                    texto_style,
                ),
            ],
        ]

        tabla_datos = Table(
            datos,
            colWidths=[
                2.5 * cm,
                doc.width - 2.5 * cm,
            ],
        )

        tabla_datos.setStyle(
            TableStyle([
                (
                    "VALIGN",
                    (0, 0),
                    (-1, -1),
                    "TOP",
                ),
                (
                    "LEFTPADDING",
                    (0, 0),
                    (-1, -1),
                    9,
                ),
                (
                    "RIGHTPADDING",
                    (0, 0),
                    (-1, -1),
                    9,
                ),
                (
                    "TOPPADDING",
                    (0, 0),
                    (-1, -1),
                    4,
                ),
                (
                    "BOTTOMPADDING",
                    (0, 0),
                    (-1, -1),
                    4,
                ),
            ])
        )

        contenido_hoja.append(tabla_datos)
        contenido_hoja.append(
            Spacer(1, 0.35 * cm)
        )

        # ========================================================
        # Resumen económico
        # ========================================================
        filas = [
            [
                "Concepto",
                "Valor",
            ],
            [
                "Total aportes",
                moneda(total_aportes),
            ],
            [
                "Intereses a pagar",
                moneda(intereses_neto),
            ],
            [
                "Subtotal aportes + intereses",
                moneda(subtotal),
            ],
            [
                "Aportes del viaje",
                moneda(total_viaje),
            ],
            [
                "TOTAL A ENTREGAR",
                moneda(total_entregar),
            ],
        ]

        tabla = Table(
            filas,
            colWidths=[
                doc.width * 0.68,
                doc.width * 0.32,
            ],
        )

        tabla.setStyle(
            TableStyle([
                # Tipografía general.
                (
                    "FONTNAME",
                    (0, 0),
                    (-1, -1),
                    "Helvetica",
                ),
                (
                    "FONTSIZE",
                    (0, 0),
                    (-1, -1),
                    10,
                ),
                (
                    "TEXTCOLOR",
                    (0, 0),
                    (-1, -1),
                    colors.black,
                ),
                (
                    "VALIGN",
                    (0, 0),
                    (-1, -1),
                    "MIDDLE",
                ),
                (
                    "ALIGN",
                    (1, 0),
                    (1, -1),
                    "RIGHT",
                ),
                (
                    "LEFTPADDING",
                    (0, 0),
                    (-1, -1),
                    10,
                ),
                (
                    "RIGHTPADDING",
                    (0, 0),
                    (-1, -1),
                    10,
                ),
                (
                    "TOPPADDING",
                    (0, 0),
                    (-1, -1),
                    7,
                ),
                (
                    "BOTTOMPADDING",
                    (0, 0),
                    (-1, -1),
                    7,
                ),

                # Encabezado verde.
                (
                    "BACKGROUND",
                    (0, 0),
                    (-1, 0),
                    verde,
                ),
                (
                    "TEXTCOLOR",
                    (0, 0),
                    (-1, 0),
                    colors.white,
                ),
                (
                    "FONTNAME",
                    (0, 0),
                    (-1, 0),
                    "Helvetica-Bold",
                ),
                (
                    "FONTSIZE",
                    (0, 0),
                    (-1, 0),
                    11,
                ),

                # Subtotal transparente, con línea dorada.
                (
                    "FONTNAME",
                    (0, 3),
                    (-1, 3),
                    "Helvetica-Bold",
                ),
                (
                    "LINEABOVE",
                    (0, 3),
                    (-1, 3),
                    0.8,
                    dorado,
                ),

                # Total final rojo.
                (
                    "BACKGROUND",
                    (0, -1),
                    (-1, -1),
                    rojo,
                ),
                (
                    "TEXTCOLOR",
                    (0, -1),
                    (-1, -1),
                    colors.white,
                ),
                (
                    "FONTNAME",
                    (0, -1),
                    (-1, -1),
                    "Helvetica-Bold",
                ),
                (
                    "FONTSIZE",
                    (0, -1),
                    (-1, -1),
                    11,
                ),
            ])
        )

        contenido_hoja.append(tabla)

    if primera_hoja:
        elements.append(
            Paragraph(
                f"No hay aportes ni aportes del viaje "
                f"para entregar en {año_actual}.",
                texto_style,
            )
        )

    if not primera_hoja:
        elements.append(KeepInFrame(doc.width, doc.height - 14, contenido_hoja, mode="shrink", hAlign="CENTER", vAlign="TOP"))

    doc.build(
        elements,
        onFirstPage=decorar_pagina,
        onLaterPages=decorar_pagina,
    )

    return response

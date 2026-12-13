from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncWeek

from inventario.models import Producto
from ventas.models import DetalleVenta, Venta


UMBRAL_STOCK_BAJO = 10


def ventas_en_periodo(fechas):
    ventas = Venta.objects.all()
    if "fecha_desde" in fechas:
        ventas = ventas.filter(fecha__date__gte=fechas["fecha_desde"])
    if "fecha_hasta" in fechas:
        ventas = ventas.filter(fecha__date__lte=fechas["fecha_hasta"])
    return ventas


def indicadores_inventario():
    return Producto.objects.aggregate(
        productos=Count("pk"),
        productos_activos=Count("pk", filter=Q(activo=True)),
        productos_stock_bajo=Count("pk", filter=Q(activo=True, stock__lte=UMBRAL_STOCK_BAJO)),
    )


def datos_para_analisis(fechas):
    ventas = ventas_en_periodo(fechas)
    productos = list(
        Producto.objects.filter(activo=True, stock__lte=UMBRAL_STOCK_BAJO)
        .order_by("stock", "pk").values("id", "nombre", "stock")[:10]
    )
    unidades = dict(
        DetalleVenta.objects.filter(venta__in=ventas, producto_id__in=[p["id"] for p in productos])
        .values("producto_id").annotate(unidades=Sum("cantidad"))
        .values_list("producto_id", "unidades")
    )
    semanas = (
        ventas.annotate(semana=TruncWeek("fecha")).values("semana")
        .annotate(ventas=Count("pk"), ingresos_clp=Sum("total", default=0))
        .order_by("-semana")[:8]
    )
    candidatos = dict(enumerate(productos, start=1))
    # Construir una lista permitida de datos. Los nombres e IDs quedan en Django.
    datos = {
        "periodo": {campo: fecha.isoformat() for campo, fecha in fechas.items()},
        "ventas_periodo": ventas.aggregate(ventas=Count("pk"), ingresos_clp=Sum("total", default=0)),
        "ultimas_semanas_con_ventas": [
            {**fila, "semana": fila["semana"].date().isoformat()} for fila in semanas
        ],
        "inventario_actual": indicadores_inventario(),
        "umbral_stock_bajo": UMBRAL_STOCK_BAJO,
        "candidatos_stock_bajo": [
            {"referencia": referencia, "stock": p["stock"], "unidades_vendidas": unidades.get(p["id"], 0)}
            for referencia, p in candidatos.items()
        ],
    }
    return datos, candidatos

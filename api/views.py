from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from inventario.models import Producto
from ventas.models import DetalleVenta, Venta

from .serializers import ProductoSerializer, ResumenFiltrosSerializer, VentaSerializer
from .filters import ProductoFilter, VentaFilter
from .gemini import generar_analisis
from .metricas import UMBRAL_STOCK_BAJO, indicadores_inventario, ventas_en_periodo


class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok"}, status=status.HTTP_200_OK)


class ResumenView(APIView):
    def get(self, request):
        filtros = ResumenFiltrosSerializer(data=request.query_params)
        filtros.is_valid(raise_exception=True)
        ventas = ventas_en_periodo(filtros.validated_data)

        ventas_por_fecha = list(
            ventas.annotate(dia=TruncDate("fecha")).values("dia")
            .annotate(ventas=Count("pk"), ingresos=Sum("total"))
            .order_by("dia")
        )
        mas_vendidos = (
            DetalleVenta.objects.filter(venta__in=ventas)
            .values("producto_id", "producto__nombre")
            .annotate(unidades=Sum("cantidad"))
            .order_by("-unidades", "producto_id")[:10]
        )
        productos = Producto.objects.all()
        stock_disponible = productos.filter(activo=True).order_by("stock", "pk")
        indicadores = indicadores_inventario()
        indicadores.update(
            ventas=sum(dia["ventas"] for dia in ventas_por_fecha),
            ingresos=sum(dia["ingresos"] for dia in ventas_por_fecha),
        )
        return Response({
            "indicadores": indicadores,
            "ventas_por_fecha": ventas_por_fecha,
            "productos_mas_vendidos": list(mas_vendidos),
            "stock_disponible": list(stock_disponible.values("id", "nombre", "stock")[:10]),
            "stock_bajo": list(stock_disponible.filter(stock__lte=UMBRAL_STOCK_BAJO).values("id", "nombre", "stock")[:10]),
            "ultimas_ventas": list(ventas.order_by("-fecha", "-pk").values("id", "fecha", "cliente", "total")[:5]),
        })


class AnalisisView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analisis"

    def post(self, request):
        filtros = ResumenFiltrosSerializer(data=request.data)
        filtros.is_valid(raise_exception=True)
        return Response(generar_analisis(filtros.validated_data))


class TienditaPagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 100


class ProductoViewSet(viewsets.ModelViewSet):
    queryset = Producto.objects.all()
    serializer_class = ProductoSerializer
    pagination_class = TienditaPagination
    filter_backends = (DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter)
    filterset_class = ProductoFilter
    search_fields = ("nombre", "descripcion")
    ordering_fields = ("id", "nombre", "precio", "stock")
    ordering = ("-id",)


class VentaViewSet(viewsets.ModelViewSet):
    queryset = Venta.objects.prefetch_related("detalles__producto").all()
    serializer_class = VentaSerializer
    pagination_class = TienditaPagination
    filter_backends = (DjangoFilterBackend, filters.OrderingFilter)
    filterset_class = VentaFilter
    ordering_fields = ("fecha", "total")
    ordering = ("-fecha",)

    @transaction.atomic
    def perform_destroy(self, instance):
        venta = get_object_or_404(Venta.objects.select_for_update(), pk=instance.pk)
        productos = venta.detalles.values("producto_id")
        list(Producto.objects.select_for_update().filter(pk__in=productos).order_by("pk"))
        venta.delete()

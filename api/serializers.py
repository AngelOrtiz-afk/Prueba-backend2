from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers

from inventario.models import Producto
from ventas.models import DetalleVenta, Venta


class ProductoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Producto
        fields = ("id", "nombre", "descripcion", "precio", "stock", "activo")


class ResumenFiltrosSerializer(serializers.Serializer):
    fecha_desde = serializers.DateField(required=False)
    fecha_hasta = serializers.DateField(required=False)

    def validate(self, attrs):
        desde = attrs.get("fecha_desde")
        hasta = attrs.get("fecha_hasta")
        if desde and hasta and desde > hasta:
            raise serializers.ValidationError(
                {"fecha_hasta": "Debe ser igual o posterior a la fecha inicial."}
            )
        return attrs


class DetalleVentaSerializer(serializers.ModelSerializer):
    class Meta:
        model = DetalleVenta
        fields = ("id", "producto", "cantidad", "precio_unitario", "subtotal")
        read_only_fields = ("id", "subtotal")
        extra_kwargs = {"cantidad": {"min_value": 1}}


class VentaSerializer(serializers.ModelSerializer):
    detalles = DetalleVentaSerializer(many=True)

    class Meta:
        model = Venta
        fields = ("id", "fecha", "cliente", "observacion", "total", "detalles")
        read_only_fields = ("id", "total")

    def validate_detalles(self, value):
        if not value:
            raise serializers.ValidationError("La venta debe incluir al menos un detalle.")
        return value

    def validate(self, attrs):
        for detail in attrs.get("detalles", []):
            producto = detail["producto"]
            if not producto.activo:
                raise serializers.ValidationError(
                    {"detalles": f"El producto {producto.pk} está inactivo y no se puede vender."}
                )
        return attrs

    @staticmethod
    def _create_details(venta, details):
        for detail in details:
            DetalleVenta.objects.create(venta=venta, **detail)

    @transaction.atomic
    def create(self, validated_data):
        details = validated_data.pop("detalles")
        venta = Venta.objects.create(**validated_data)
        productos = {detalle["producto"].pk for detalle in details}
        list(Producto.objects.select_for_update().filter(pk__in=productos).order_by("pk"))
        try:
            self._create_details(venta, details)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from exc
        return venta

    @transaction.atomic
    def update(self, instance, validated_data):
        details = validated_data.pop("detalles", None)
        instance = get_object_or_404(Venta.objects.select_for_update(), pk=instance.pk)
        for attribute, value in validated_data.items():
            setattr(instance, attribute, value)
        if validated_data:
            instance.save(update_fields=tuple(validated_data))

        if details is not None:
            anteriores = list(instance.detalles.all())
            productos = {detalle.producto_id for detalle in anteriores}
            productos.update(detalle["producto"].pk for detalle in details)
            # Lock all affected stock rows in a consistent order before replacing details.
            list(Producto.objects.select_for_update().filter(pk__in=productos).order_by("pk"))
            for detalle in anteriores:
                detalle.delete()
            try:
                self._create_details(instance, details)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    exc.message_dict if hasattr(exc, "message_dict") else exc.messages
                ) from exc
        return instance

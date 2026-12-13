from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from inventario.models import Producto
from ventas.models import DetalleVenta, Venta


class ApiTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="api-user",
            password="test-password",
        )

    def setUp(self):
        self.client.force_authenticate(self.user)

    def test_producto_list_can_be_filtered_and_searched(self):
        Producto.objects.create(nombre="Pan", descripcion="Horneado", precio=100, stock=5)
        Producto.objects.create(nombre="Leche", descripcion="Lácteo", precio=200, stock=3, activo=False)

        response = self.client.get("/api/productos/?activo=true&search=Pan")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["nombre"], "Pan")

    def test_producto_list_orders_newest_by_default_and_supports_name_ordering_with_jwt(self):
        self.client.force_authenticate(user=None)
        token_response = self.client.post(
            "/api/token/",
            {"username": "api-user", "password": "test-password"},
            format="json",
        )
        self.assertEqual(token_response.status_code, status.HTTP_200_OK)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )

        created_products = []
        for nombre in ("Zeta", "Alfa", "Beta"):
            response = self.client.post(
                "/api/productos/",
                {"nombre": nombre, "precio": 100, "stock": 5},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            created_products.append(response.data)

        response = self.client.get("/api/productos/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"][0]["id"], created_products[-1]["id"])

        response = self.client.get("/api/productos/?ordering=nombre")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [producto["nombre"] for producto in response.data["results"]],
            ["Alfa", "Beta", "Zeta"],
        )

    def test_venta_creation_reuses_stock_and_total_logic(self):
        producto = Producto.objects.create(nombre="Pan", precio=100, stock=5)

        response = self.client.post(
            "/api/ventas/",
            {
                "cliente": "Ana",
                "detalles": [{"producto": producto.pk, "cantidad": 2}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        venta = Venta.objects.get(pk=response.data["id"])
        detalle = DetalleVenta.objects.get(venta=venta)
        producto.refresh_from_db()
        self.assertEqual(venta.total, 200)
        self.assertEqual(detalle.precio_unitario, 100)
        self.assertEqual(producto.stock, 3)

    def test_venta_deletion_restores_stock(self):
        producto = Producto.objects.create(nombre="Pan", precio=100, stock=5)
        venta = Venta.objects.create(cliente="Ana")
        DetalleVenta.objects.create(venta=venta, producto=producto, cantidad=2)

        response = self.client.delete(f"/api/ventas/{venta.pk}/")

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        producto.refresh_from_db()
        self.assertEqual(producto.stock, 5)

    def test_venta_update_restores_stock_and_returns_updated_details(self):
        pan = Producto.objects.create(nombre="Pan", precio=100, stock=5)
        leche = Producto.objects.create(nombre="Leche", precio=200, stock=8)
        venta = Venta.objects.create()
        DetalleVenta.objects.create(venta=venta, producto=pan, cantidad=3)
        DetalleVenta.objects.create(venta=venta, producto=leche, cantidad=1)

        response = self.client.patch(
            f"/api/ventas/{venta.pk}/",
            {"detalles": [{"producto": pan.pk, "cantidad": 2}]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total"], 200)
        self.assertEqual(len(response.data["detalles"]), 1)
        self.assertEqual(response.data["detalles"][0]["cantidad"], 2)
        pan.refresh_from_db()
        leche.refresh_from_db()
        self.assertEqual((pan.stock, leche.stock), (3, 8))

    def test_venta_update_rolls_back_every_change_when_replacement_fails(self):
        pan = Producto.objects.create(nombre="Pan", precio=100, stock=5)
        leche = Producto.objects.create(nombre="Leche", precio=200, stock=1)
        venta = Venta.objects.create(cliente="Ana")
        detalle = DetalleVenta.objects.create(venta=venta, producto=pan, cantidad=3)

        response = self.client.patch(
            f"/api/ventas/{venta.pk}/",
            {
                "cliente": "Eva",
                "detalles": [
                    {"producto": pan.pk, "cantidad": 1},
                    {"producto": leche.pk, "cantidad": 2},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        venta.refresh_from_db()
        pan.refresh_from_db()
        leche.refresh_from_db()
        self.assertEqual((venta.cliente, venta.total), ("Ana", 300))
        self.assertEqual(list(venta.detalles.values_list("id", "cantidad")), [(detalle.pk, 3)])
        self.assertEqual((pan.stock, leche.stock), (2, 1))

    def test_product_selector_can_follow_paginated_active_products(self):
        productos = [
            Producto.objects.create(nombre=f"Pan {'a' * index}", precio=100, stock=5)
            for index in range(1, 102)
        ]
        Producto.objects.create(nombre="Inactivo", precio=100, stock=0, activo=False)

        first = self.client.get("/api/productos/?activo=true&ordering=id&page_size=100")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(len(first.data["results"]), 100)
        self.assertIsNotNone(first.data["next"])
        second = self.client.get(first.data["next"])
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        ids = [row["id"] for page in (first, second) for row in page.data["results"]]
        self.assertEqual(ids, [producto.pk for producto in productos])
        self.assertIsNone(second.data["next"])

    def test_resumen_aggregates_sales_using_inclusive_chilean_dates(self):
        pan = Producto.objects.create(nombre="Pan", precio=100, stock=10)
        leche = Producto.objects.create(nombre="Leche", precio=200, stock=20)
        Producto.objects.create(nombre="Inactivo", precio=300, stock=1, activo=False)
        primera = Venta.objects.create(fecha=datetime(2026, 7, 2, 2, tzinfo=timezone.utc))
        segunda = Venta.objects.create(fecha=datetime(2026, 7, 2, 6, tzinfo=timezone.utc))
        DetalleVenta.objects.create(venta=primera, producto=pan, cantidad=3)
        DetalleVenta.objects.create(venta=primera, producto=leche, cantidad=1)
        DetalleVenta.objects.create(venta=segunda, producto=leche, cantidad=6)

        response = self.client.get("/api/resumen/?fecha_desde=2026-07-01&fecha_hasta=2026-07-01")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["ventas_por_fecha"], [
            {"dia": "2026-07-01", "ventas": 1, "ingresos": 500},
        ])
        self.assertEqual(response.data["indicadores"], {
            "productos": 3, "productos_activos": 2, "productos_stock_bajo": 1,
            "ventas": 1, "ingresos": 500,
        })
        self.assertEqual([p["unidades"] for p in response.data["productos_mas_vendidos"]], [3, 1])
        self.assertEqual([p["stock"] for p in response.data["stock_disponible"]], [7, 13])
        self.assertEqual([v["id"] for v in response.data["ultimas_ventas"]], [primera.pk])

    def test_resumen_handles_empty_data_and_rejects_invalid_dates_and_anonymous_access(self):
        response = self.client.get("/api/resumen/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["indicadores"]["ingresos"], 0)
        self.assertEqual(response.data["ventas_por_fecha"], [])
        self.assertEqual(response.data["stock_disponible"], [])
        for query in ("fecha_desde=incorrecta", "fecha_desde=2026-07-02&fecha_hasta=2026-07-01"):
            with self.subTest(query=query):
                response = self.client.get(f"/api/resumen/?{query}")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.logout()
        self.assertEqual(self.client.get("/api/resumen/").status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthenticated_access_is_rejected(self):
        self.client.logout()

        response = self.client.get("/api/productos/")

        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_insufficient_stock_and_inactive_product_return_400(self):
        producto = Producto.objects.create(nombre="Pan", precio=100, stock=1)
        for cantidad in (0, 2):
            with self.subTest(cantidad=cantidad):
                response = self.client.post(
                    "/api/ventas/",
                    {"detalles": [{"producto": producto.pk, "cantidad": cantidad}]},
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Venta.objects.exists())

        producto.activo = False
        producto.save(update_fields=("activo",))
        response = self.client.post(
            "/api/ventas/",
            {"detalles": [{"producto": producto.pk, "cantidad": 1}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_deleting_product_with_sales_returns_409(self):
        producto = Producto.objects.create(nombre="Pan", precio=100, stock=2)
        venta = Venta.objects.create(cliente="Ana")
        DetalleVenta.objects.create(venta=venta, producto=producto, cantidad=1)

        response = self.client.delete(f"/api/productos/{producto.pk}/")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("activo=false", response.data["detail"])

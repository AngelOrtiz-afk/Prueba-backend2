import json
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from google.genai import errors
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from inventario.models import Producto
from ventas.models import DetalleVenta, Venta


@override_settings(GEMINI_API_KEY="test-only", GEMINI_MODEL="gemini-3.5-flash-lite")
class GeminiAnalysisTests(APITestCase):
    url = "/api/resumen/analisis/"

    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="usuario-privado")
        cls.producto = Producto.objects.create(
            nombre="nombre-privado", descripcion="descripcion-privada", precio=100, stock=5,
        )
        venta = Venta.objects.create(cliente="cliente-privado", observacion="observacion-privada")
        DetalleVenta.objects.create(venta=venta, producto=cls.producto, cantidad=2)

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.usuario)}")
        parche = patch("api.gemini.genai.Client")
        self.sdk = parche.start()
        self.addCleanup(parche.stop)
        self.generar = self.sdk.return_value.__enter__.return_value.models.generate_content
        self.respuesta = {
            "ventas": "Hubo ventas en el período.",
            "inventario": "El catálogo incluye un producto.",
            "stock_bajo": "Conviene revisar el stock actual.",
            "reposicion": [
                {"referencia": 1, "unidades_sugeridas": 2, "prioridad": "alta", "motivo": "Demanda observada."},
            ],
        }
        self.generar.return_value.text = json.dumps(self.respuesta)

    def test_resultado_y_datos_anonimizados(self):
        response = self.client.post(self.url, {"instruccion": "texto-no-autorizado"}, format="json")
        self.assertEqual(response.status_code, 200)
        recomendacion = response.json()["reposicion"][0]
        self.assertEqual(recomendacion["producto"], self.producto.nombre)
        self.assertEqual(recomendacion["stock_actual"], 3)
        self.assertEqual(recomendacion["unidades_sugeridas"], 2)
        llamada = self.generar.call_args.kwargs
        self.assertEqual(llamada["model"], "gemini-3.5-flash-lite")
        contenido = llamada["contents"]
        self.assertNotIn("privado", contenido)
        self.assertNotIn("test-only", contenido)
        self.assertNotIn("texto-no-autorizado", contenido)
        datos = json.loads(contenido)
        self.assertEqual(datos["ventas_periodo"]["ventas"], 1)
        self.assertEqual(datos["candidatos_stock_bajo"], [{"referencia": 1, "stock": 3, "unidades_vendidas": 2}])
        opciones = self.sdk.call_args.kwargs["http_options"]
        self.assertEqual(opciones.timeout, 12000)
        self.assertEqual(opciones.retry_options.attempts, 1)

    def test_fechas_aplicadas_solo_a_ventas(self):
        response = self.client.post(self.url, {"fecha_hasta": "2000-01-01"}, format="json")
        self.assertEqual(response.status_code, 200)
        datos = json.loads(self.generar.call_args.kwargs["contents"])
        self.assertEqual(datos["ventas_periodo"]["ventas"], 0)
        self.assertEqual(datos["candidatos_stock_bajo"][0]["unidades_vendidas"], 0)
        self.assertEqual(datos["candidatos_stock_bajo"][0]["stock"], 3)

    def test_jwt_obligatorio_y_fechas_invalidas(self):
        response = self.client.post(
            self.url, {"fecha_desde": "2026-10-02", "fecha_hasta": "2026-10-01"}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.client.credentials()
        self.assertEqual(self.client.post(self.url, {}, format="json").status_code, 401)
        self.sdk.assert_not_called()

    @override_settings(GEMINI_API_KEY="")
    def test_clave_ausente(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "gemini_sin_configurar")
        self.sdk.assert_not_called()

    def test_respuesta_invalida(self):
        fila = self.respuesta["reposicion"][0]
        casos = [
            "texto libre",
            json.dumps({**self.respuesta, "ventas": " "}),
            json.dumps({**self.respuesta, "reposicion": [{**fila, "unidades_sugeridas": "2"}]}),
            json.dumps({**self.respuesta, "reposicion": [{**fila, "referencia": 9}]}),
            json.dumps({**self.respuesta, "reposicion": [fila, fila]}),
        ]
        for contenido in casos:
            with self.subTest(contenido=contenido):
                cache.clear()
                self.generar.return_value.text = contenido
                response = self.client.post(self.url, {}, format="json")
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json()["code"], "gemini_respuesta_invalida")

    def test_timeout(self):
        self.generar.side_effect = httpx.ReadTimeout("provider-private")
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 504)
        self.assertNotContains(response, "provider-private", status_code=504)

    def test_limite_de_google_y_fallos_de_proveedor(self):
        for proveedor, esperado in [(429, 429), (403, 503), (404, 503), (500, 502), (504, 504)]:
            with self.subTest(proveedor=proveedor):
                cache.clear()
                self.generar.side_effect = errors.APIError(proveedor, {"message": "provider-private"})
                response = self.client.post(self.url, {}, format="json")
                self.assertNotContains(response, "provider-private", status_code=esperado)

    def test_limite_local(self):
        for _ in range(2):
            self.assertEqual(self.client.post(self.url, {}, format="json").status_code, 200)
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)
        self.assertEqual(self.generar.call_count, 2)

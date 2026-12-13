import json
from typing import Literal

import httpx
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ConfigDict, Field, field_validator
from rest_framework.exceptions import APIException, Throttled

from .metricas import datos_para_analisis


INSTRUCCIONES = (
    "Analiza las métricas agregadas de una tienda en español. Basa las conclusiones "
    "solo en los datos recibidos. Los totales abarcan el periodo solicitado; la serie "
    "muestra hasta ocho semanas con ventas y el stock corresponde al momento actual. "
    "Indica si faltan datos para inferir tendencias. Sugiere reposición solo para "
    "referencias de candidatos_stock_bajo. Prioriza según stock y demanda observada. "
    "Si la demanda no justifica un pedido, omite ese candidato. Justifica la cantidad "
    "sugerida sin inventar plazos, demanda futura ni datos de proveedores. Usa textos "
    "breves sin Markdown. Devuelve hasta cinco recomendaciones distintas."
)


def texto_breve(value):
    value = value.strip()
    if not value or len(value) > 600:
        raise ValueError("Texto vacío o demasiado largo")
    return value


class Reposicion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    referencia: int = Field(ge=1, le=10)
    unidades_sugeridas: int = Field(ge=1, le=100000)
    prioridad: Literal["alta", "media", "baja"]
    motivo: str

    validar_motivo = field_validator("motivo")(texto_breve)


class Analisis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    ventas: str
    inventario: str
    stock_bajo: str
    reposicion: list[Reposicion] = Field(max_length=5)

    validar_textos = field_validator("ventas", "inventario", "stock_bajo")(texto_breve)


class ErrorGemini(APIException):
    def __init__(self, status_code, code, detail):
        self.status_code = status_code
        self.detail = {"code": code, "detail": detail}


def generar_analisis(fechas):
    if not settings.GEMINI_API_KEY:
        raise ErrorGemini(503, "gemini_sin_configurar", "El análisis con Gemini aún no está configurado.")

    datos, candidatos = datos_para_analisis(fechas)
    try:
        with genai.Client(
            api_key=settings.GEMINI_API_KEY,
            vertexai=False,
            http_options=types.HttpOptions(
                timeout=12000, retry_options=types.HttpRetryOptions(attempts=1),
            ),
        ) as cliente:
            respuesta = cliente.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=json.dumps(datos, cls=DjangoJSONEncoder),
                config=types.GenerateContentConfig(
                    system_instruction=INSTRUCCIONES,
                    response_mime_type="application/json",
                    response_json_schema=Analisis.model_json_schema(),
                    max_output_tokens=2048,
                ),
            )
    except httpx.TimeoutException:
        raise ErrorGemini(504, "gemini_timeout", "Gemini tardó demasiado en responder.") from None
    except errors.APIError as exc:
        if exc.code == 429:
            raise Throttled(detail="Se alcanzó la cuota de Gemini. Vuelve a intentarlo más tarde.") from None
        if exc.code in (408, 504):
            raise ErrorGemini(504, "gemini_timeout", "Gemini tardó demasiado en responder.") from None
        if exc.code in (401, 403, 404):
            raise ErrorGemini(503, "gemini_no_disponible", "Gemini no está disponible para este proyecto o modelo.") from None
        raise ErrorGemini(502, "gemini_error", "Gemini no pudo generar el análisis.") from None
    except httpx.HTTPError:
        raise ErrorGemini(502, "gemini_error", "No fue posible conectar con Gemini.") from None

    try:
        analisis = Analisis.model_validate_json(respuesta.text or "")
        referencias = [fila.referencia for fila in analisis.reposicion]
        if len(set(referencias)) != len(referencias) or set(referencias) - candidatos.keys():
            raise ValueError("Referencias de reposición inválidas")
    except ValueError:
        raise ErrorGemini(502, "gemini_respuesta_invalida", "Gemini devolvió un análisis incompleto o inválido.") from None

    resultado = analisis.model_dump(exclude={"reposicion"})
    resultado["reposicion"] = [
        {
            **fila.model_dump(exclude={"referencia"}),
            "producto_id": candidatos[fila.referencia]["id"],
            "producto": candidatos[fila.referencia]["nombre"],
            "stock_actual": candidatos[fila.referencia]["stock"],
        }
        for fila in analisis.reposicion
    ]
    return resultado

# Registro de pruebas del cierre técnico

**Fecha:** 13 de diciembre de 2026. Bases locales Django `5913ba34833fb0069f0d88c6f01cf447426f9232` y React `8d56d8c0239b66a2dbd4858e43a016f3921142dc`, con el cierre técnico aplicado localmente.

| Suite | Total | Aprobadas | Fallidas | Entorno |
|---|---:|---:|---:|---|
| `inventario/tests.py` | 27 | 27 | 0 | Cliente de pruebas Django y SQLite en memoria. |
| `api/tests.py` | 12 | 12 | 0 | API local, JWT local y SQLite en memoria. Incluye las métricas y los filtros que alimentan Chart.js. |
| `api/test_gemini.py` | 8 | 8 | 0 | API local y SQLite en memoria. El cliente de Google se sustituye por un mock para verificar el contrato y simular respuestas y fallos. |
| `tests/productos.test.js` | 1 | 1 | 0 | Node con respuestas HTTP controladas para la paginación de 101 productos y el caso de fallo. |
| **Total** | **48** | **48** | **0** | **Todas locales.** |

Las ocho pruebas de Gemini cubren resultado y agregados anonimizados, aplicación del período a ventas, JWT y fechas inválidas, clave ausente, respuesta inválida, timeout, cuota y fallos del proveedor, y límite local. Los estados de error en la salida de Django son esperados en esos casos. `--verbosity 2` muestra los 47 nombres individuales y su resultado.

## Repetir en PowerShell

Desde el repositorio Django, usa un entorno virtual con las dependencias de `requirements.txt`. En el espacio auditado está en `..\venv`. El comando deshabilita la lectura de `.env`, usa una URL de arranque local ficticia y sustituye la configuración de base de datos antes de iniciar Django. Las migraciones de prueba se ejecutan exclusivamente en SQLite en memoria.

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
@'
import os
import sys
from unittest.mock import patch

os.environ.update(
    DJANGO_SETTINGS_MODULE="core.settings",
    SECRET_KEY="audit-local-only-" * 4,
    DATABASE_URL="postgresql://audit:audit@127.0.0.1:1/audit",
    GEMINI_API_KEY="",
)
sys.argv = ["manage.py", "test", "--verbosity", "2"]

with patch("dotenv.load_dotenv", return_value=False):
    from django.conf import settings

    settings.DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    }
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
'@ | ..\venv\Scripts\python.exe -
```

Desde el frontend con Node compatible con Vite 7, instala con `npm ci` si necesitas reconstruir las dependencias. El cierre se verificó con Node `v24.19.0` y las dependencias locales instaladas.

```powershell
npm.cmd test
$env:VERCEL_ENV = 'production'
$env:VITE_API_URL = 'https://prueba-backend2.vercel.app/api'
$auditOut = Join-Path ([System.IO.Path]::GetTempPath()) ('tiendita-es04-' + [guid]::NewGuid())
npm.cmd run build -- --configLoader runner --outDir $auditOut
```

Vite 7.3.8 compiló correctamente. Mostró una advertencia por el tamaño del JavaScript principal, de 500,79 kB minificado. El build en modo producción genera archivos locales y no despliega.

## Comprobaciones separadas en producción

Estas solicitudes públicas se ejecutaron contra los despliegues existentes. Se registran aparte de las 48 pruebas locales. El endpoint de salud comprueba que Django responde. Las lecturas autenticadas de Supabase y la generación real de Gemini corresponden a la evidencia histórica del 10 de diciembre.

| Solicitud pública | Resultado observado |
|---|---|
| `GET https://tiendita-client-jlt1.vercel.app/` | `200` |
| `GET https://tiendita-client-jlt1.vercel.app/resumen` | `200` |
| `GET https://prueba-backend2.vercel.app/api/health/` | `200` |
| `GET https://prueba-backend2.vercel.app/api/resumen/` sin JWT | `401` |
| `OPTIONS /api/resumen/` con origen del frontend y cabecera solicitada `authorization` | `200` con `Access-Control-Allow-Origin` igual al origen publicado |
| El mismo `OPTIONS` con origen `https://audit.invalid` | `200` sin `Access-Control-Allow-Origin` |

```powershell
$backend = 'https://prueba-backend2.vercel.app'
$frontend = 'https://tiendita-client-jlt1.vercel.app'
foreach ($url in @("$frontend/", "$frontend/resumen", "$backend/api/health/", "$backend/api/resumen/")) {
    curl.exe -sS -o NUL -w "%{http_code} %{url_effective}\n" "$url"
}
foreach ($origin in @($frontend, 'https://audit.invalid')) {
    curl.exe -sS -D - -o NUL -X OPTIONS -H "Origin: $origin" -H 'Access-Control-Request-Method: GET' -H 'Access-Control-Request-Headers: authorization' "$backend/api/resumen/"
}
```

La comprobación del cierre no inició sesión en producción, no escribió datos en Supabase y no llamó al proveedor Gemini.

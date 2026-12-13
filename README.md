# La Tiendita

Aplicación Django para administrar productos y ventas. El CRUD web conserva
sus rutas existentes y requiere sesión. Los estáticos se sirven con WhiteNoise.

El resumen ayuda a quien administra la tienda a comparar ventas e ingresos y
a identificar faltantes de inventario. Los gráficos permiten explorar el período.
Gemini complementa ese flujo con un análisis de las métricas y sugerencias de
reposición que el usuario puede revisar antes de decidir una compra.

## Usuarios y permisos

El sistema está pensado para el personal que gestiona el inventario y las ventas
de la tienda. Las vistas web de Django requieren sesión. La API exige JWT para
productos, ventas, métricas y análisis. Cualquier usuario autenticado de la API
puede operar sobre los recursos del negocio. La API carece de roles diferenciados
por función y de permisos por registro. El acceso al panel Django Admin requiere
una cuenta activa con acceso de personal y se rige por los permisos estándar de
Django. El endpoint de salud es público.

En Postman, selecciona un entorno privado y completa `username` y `password`
localmente antes de solicitar un JWT. La colección se distribuye con ambos campos
vacíos.

## Arquitectura

```mermaid
flowchart LR
    subgraph C["Cliente público en Vercel"]
        React["React / Vite · formulario y filtros"]
        Charts["Chart.js · cuatro gráficos"]
        React --> Charts
    end
    subgraph B["Backend en Vercel · límite de confianza"]
        API["Django REST · JWT, permisos y CORS"]
        Metrics["Consultas y agregación"]
        Service["SDK google-genai · esquema y timeout"]
        API --> Metrics
        API --> Service
        Metrics -- "Solo agregados y referencias temporales" --> Service
    end
    React <-->|"HTTPS · JWT · JSON"| API
    Metrics <-->|"Conexión PostgreSQL TLS"| DB["Supabase"]
    Service <-->|"HTTPS · clave del backend · JSON validado en Django"| AI["Gemini Developer API"]
```

[Diagrama SVG para la presentación](docs/es04/arquitectura.svg) · [Evidencias y pruebas](docs/es04/README.md)

Los nombres y las referencias de base de datos se vinculan en Django.
El cliente solo envía filtros y JWT. CORS admite el origen de la aplicación.
La cuenta de prueba se facilita por un canal privado autorizado por el equipo.

Se utilizó IA generativa como apoyo para implementar, depurar, probar y
documentar esta entrega. Los integrantes deben poder explicar y modificar
el código durante la demostración.

## Desarrollo local

1. Crear un entorno virtual e instalar dependencias:
   `pip install -r requirements.txt`.
2. Copiar `.env.example` a `.env` y completar variables locales sin
   versionar el archivo.
3. Ejecutar `python manage.py migrate`, crear un usuario con
   `python manage.py createsuperuser` y arrancar con `python manage.py runserver`.

El administrador está en `/admin/`; el CRUD web está en `/` y `/ventas/`.
La API usa JWT mediante el encabezado `Authorization: Bearer <access>`.

## API REST

La API está bajo `/api/`. Los endpoints de productos y ventas requieren un
token JWT; `/api/health/` es público.

| Método | Endpoint | Descripción |
|---|---|---|
| POST | `/api/token/` | Obtener access y refresh tokens |
| POST | `/api/token/refresh/` | Renovar el access token |
| GET | `/api/health/` | Comprobar disponibilidad sin autenticación |
| GET | `/api/resumen/` | Obtener indicadores y series del dashboard con JWT |
| POST | `/api/resumen/analisis/` | Analizar métricas y sugerir reposición con Gemini y JWT |
| GET/POST | `/api/productos/` | Listar o crear productos |
| GET/PUT/PATCH/DELETE | `/api/productos/{id}/` | Consultar, editar o eliminar producto |
| GET/POST | `/api/ventas/` | Listar o crear ventas |
| GET/PUT/PATCH/DELETE | `/api/ventas/{id}/` | Consultar, reemplazar detalles o eliminar venta |

`detalles` es escribible al crear o editar una venta. Si se envía en una
edición, reemplaza la lista completa: primero se eliminan los detalles
anteriores (su `delete()` repone stock) y después se crean los nuevos (su
`save()` descuenta stock y recalcula el total), todo dentro de una transacción.

Ejemplo de creación de venta:

```http
POST /api/ventas/
Authorization: Bearer <access>
Content-Type: application/json

{
  "cliente": "Ana López",
  "detalles": [
    {"producto": 1, "cantidad": 2}
  ]
}
```

La respuesta incluye `total`, `precio_unitario` y `subtotal` calculados.
Producto inactivo o stock insuficiente devuelve `400`; intentar borrar un
producto con ventas devuelve `409` con el mensaje para desactivarlo.
Los errores JSON usan `detail` o `errors`; los errores de autenticación y
permisos usan el formato estándar de DRF.

### Filtros, búsqueda y orden

- Productos: `activo`, `precio_min`, `precio_max`, `stock_min`, `stock_max`.
- Ventas: `fecha_desde`, `fecha_hasta`, `cliente`.
- Búsqueda de productos: `search=texto` sobre nombre y descripción.
- Orden: `ordering=nombre`, `ordering=-precio`, `ordering=fecha` o
  `ordering=-total`.
- Paginación: `page` con 10 elementos por defecto. Productos y ventas aceptan
  `page_size` hasta 100.

Ejemplo: `/api/productos/?activo=true&precio_min=100&stock_max=20&search=pan`.

### Métricas del negocio

`GET /api/resumen/?fecha_desde=2026-07-01&fecha_hasta=2026-07-31` requiere
un JWT válido. Ambos filtros son opcionales, inclusivos y usan fechas
`AAAA-MM-DD` en la zona horaria de Santiago. Un formato inválido o un rango
invertido devuelve `400`.

- `indicadores` incluye ingresos en CLP, número de ventas y conteos actuales de productos.
- `ventas_por_fecha` agrupa el número de ventas e ingresos en días con actividad.
- `productos_mas_vendidos` devuelve hasta diez productos por unidades vendidas en el período.
- `stock_disponible` devuelve hasta diez productos activos con menor stock actual.
- `stock_bajo` contiene productos activos con hasta diez unidades y
  `ultimas_ventas` contiene hasta cinco ventas del período.

El filtro de fechas afecta las ventas y sus agregaciones. Los conteos de
productos y el stock reflejan el catálogo actual. Una respuesta sin actividad
devuelve indicadores de ventas e ingresos en cero y series de ventas vacías.

Para verificar el backend, usa `python manage.py check` y ejecuta
`python manage.py test` con una configuración de base de pruebas separada de
la de producción. La suite cubre paginación, edición de ventas, reversión
de cambios, fechas del resumen y acceso sin autenticación.

### Análisis con Gemini

En **Resumen**, aplica las fechas deseadas y pulsa **Generar análisis**. El
cliente envía los filtros aplicados en un POST con JWT. Para probarlo en
Postman, usa **Obtener JWT** y luego **Análisis con Gemini**.

```http
POST /api/resumen/analisis/
Authorization: Bearer <access>
Content-Type: application/json

{"fecha_desde":"2026-07-01","fecha_hasta":"2026-07-31"}
```

Los dos filtros son opcionales. El backend consulta las ventas del período y
el inventario actual en PostgreSQL. Gemini recibe totales, hasta ocho semanas
con ventas y hasta diez candidatos a reposición identificados por referencias
temporales. Los nombres de productos se añaden a la respuesta en Django. Los
campos de clientes, observaciones, descripciones, nombres de productos y
credenciales de la aplicación quedan fuera de la solicitud a Gemini. La clave
de Gemini se usa únicamente para autenticar el SDK con Google.

La respuesta JSON trae `ventas`, `inventario`, `stock_bajo` y `reposicion`.
Cada sugerencia incluye `producto_id`, `producto`, `stock_actual`,
`unidades_sugeridas`, `prioridad` y `motivo`. El backend valida el esquema,
las cantidades y las referencias antes de responder. Las sugerencias son
informativas.

El endpoint aplica dos solicitudes por minuto y usuario en la caché del
proceso. En Vercel, la cuota del proyecto de Google es el límite compartido
entre instancias. Se aplica un timeout HTTP de 12 segundos y un máximo de
2048 tokens de salida por llamada. Cada solicitud realiza un solo intento.
Los errores habituales son `400` para fechas inválidas, `401` sin JWT,
`429` por límites, `502` por respuesta inválida o fallo del proveedor,
`503` por configuración o acceso al modelo y `504` por timeout.

Para pruebas locales, instala `requirements.txt` y configura en el `.env`
del backend `GEMINI_API_KEY` y `GEMINI_MODEL=gemini-3.5-flash-lite`. Confirma
el nivel y los límites concretos del proyecto en
[Google AI Studio](https://aistudio.google.com/usage). El modelo dispone de
[cuota gratuita para entrada y salida](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite#pricing).
Usa un proyecto Free Tier sin facturación activa. Las pruebas automatizadas
simulan Google y pueden ejecutarse sin clave ni consumo de cuota con
`python manage.py test api.test_gemini` en una base de pruebas.

#### Límites de Free Tier

- Google aplica límites por proyecto y modelo. Consulta los valores vigentes
  de solicitudes por minuto, tokens de entrada por minuto y solicitudes por
  día en [AI Studio](https://aistudio.google.com/rate-limit). El límite diario
  se reinicia a medianoche del Pacífico.
- Si hay un `429`, espera a que se libere la cuota correspondiente. El
  backend informa el error y conserva un solo intento por solicitud.
- La respuesta puede variar o llegar incompleta. El backend descarta las
  respuestas que incumplen el esquema. Las recomendaciones requieren
  revisión humana antes de reponer stock.
- Google indica que los datos del nivel gratuito pueden usarse para mejorar
  sus productos. El backend comparte únicamente los agregados descritos
  arriba. Consulta las [condiciones de Gemini](https://ai.google.dev/gemini-api/terms)
  y las [cuotas oficiales](https://ai.google.dev/gemini-api/docs/rate-limits).

## URL pública de la API

- API: https://prueba-backend2.vercel.app/api/
- Salud: https://prueba-backend2.vercel.app/api/health/
- Cliente: https://tiendita-client-jlt1.vercel.app
- `CORS_ALLOWED_ORIGINS` está configurada con el origen
  `https://tiendita-client-jlt1.vercel.app`.

## Variables de entorno

Requeridas:

- `SECRET_KEY`: clave secreta de Django.
- `DEBUG`: `False` en producción.
- `ALLOWED_HOSTS`: incluir el dominio de Vercel, por ejemplo `.vercel.app`.
- `CSRF_TRUSTED_ORIGINS`: incluir `https://*.vercel.app`.
- `DATABASE_URL`: URL PostgreSQL de Supabase; en producción se recomienda el
  pooler de transacción en puerto `6543`.

Alternativamente, para desarrollo se pueden usar `DB_HOST`, `DB_PORT`,
`DB_NAME`, `DB_USER` y `DB_PASSWORD`. Para ejecutar migraciones con la conexión
directa o el session pooler (puerto `5432`), definir temporalmente
`DATABASE_URL_MIGRATIONS`; `manage.py migrate` la selecciona automáticamente.
`DB_SSLMODE` es opcional y por defecto vale `require`.

Para habilitar Gemini en Vercel, abre **teamrocket4 → prueba-backend2 →
Settings → Environment Variables**. Agrega `GEMINI_API_KEY` con el tipo
**Sensitive / Secret** en el entorno **Production**. Agrega
`GEMINI_MODEL=gemini-3.5-flash-lite` como variable de configuración. El
frontend y Postman usan JWT de La Tiendita. Guarda la clave de Google solo
en el backend, fuera del repositorio y de variables `VITE_*`. Las variables
se aplican a partir del siguiente despliegue.

## Despliegue en Vercel y Supabase

1. Crear el proyecto PostgreSQL en Supabase.
2. Configurar en Vercel las variables anteriores, sin incluir valores reales en
   el repositorio. Usar el pooler de transacción para `DATABASE_URL`.
3. Ejecutar las migraciones desde un entorno administrativo usando
   `DATABASE_URL_MIGRATIONS` y `python manage.py migrate`.
4. Crear el superusuario mediante una ejecución segura de administración.
5. Desplegar Vercel. El preset Django en `vercel.json` detecta
   `core.wsgi.application` y ejecuta `collectstatic` durante el build.

El filesystem de la función es efímero y de solo lectura durante la ejecución;
por eso no se guardan archivos subidos y `CONN_MAX_AGE=0` desactiva conexiones
persistentes. `DISABLE_SERVER_SIDE_CURSORS=True` evita cursores incompatibles
con el pooler de transacción.

### Row Level Security (SQL no ejecutado)

Supabase expone las tablas mediante su API REST cuando se habilita el acceso
correspondiente. Django se conecta como usuario de aplicación y no debe
confiar en la anon key para proteger filas. RLS añade una segunda barrera en
PostgreSQL. Este SQL es una plantilla para revisar y ejecutar con el rol
administrador de Supabase; no se ejecuta desde este proyecto:

```sql
do $$
declare
  tabla record;
begin
  for tabla in
    select schemaname, tablename
    from pg_tables
    where schemaname in ('public')
      and tablename not in ('spatial_ref_sys')
  loop
    execute format('alter table %I.%I enable row level security',
                   tabla.schemaname, tabla.tablename);
  end loop;
end $$;
```

Activar RLS sin crear políticas bloquea el acceso de roles sin bypass, por lo
que las políticas deben definirse según el modelo de autorización antes de
exponer tablas a la anon key. Nunca se debe conceder a la anon key el rol de
servicio ni credenciales de Django.

## Verificación

Ejecutar `python manage.py check` y `python manage.py test`. Si la base de
pruebas PostgreSQL ya existe, usar `python manage.py test --keepdb`.

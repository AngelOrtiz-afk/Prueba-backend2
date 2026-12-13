# Evidencias técnicas de la Evaluación Sumativa 4

Los archivos originales siguen en la raíz del espacio de trabajo. Las copias de los registros omiten el detalle de identificación de la cuenta usada en las pruebas autenticadas. La captura PNG se conserva sin cambios.

La entrega de la Evaluación Sumativa 4 es individual. Las referencias a dos integrantes pertenecen a los registros históricos.

| Evidencia | Fecha | Escenario y resultado registrado | Commit comprobado |
|---|---|---|---|
| [Captura de ventas](evidencias/es04-grafico-ventas.png) | Referenciada en el registro del 10 de diciembre de 2026. La imagen no muestra fecha de captura. | Gráfico de barras con el número de ventas por día. | Sin SHA de Git asociado en la captura o en su referencia. |
| [Registro de Gemini](evidencias/evidencia-es04-gemini-2026-12-10.txt) | 10 de diciembre de 2026 | Solicitudes públicas y autenticadas, análisis válido `200`, fechas invertidas `400`, acceso sin JWT `401`, gráficos con datos reales y revisión a 375 px. Incluye las pruebas locales de Gemini simulado. | El registro identifica despliegues de Vercel. El SHA Git de esos despliegues queda sin confirmar. |
| [Registro de Vercel](evidencias/evidencia-vercel-2026-12-10.txt) | 10 de diciembre de 2026 | Despliegues Django y React, CORS, login, renovación de JWT, gráficos con datos reales y una prueba aparte con respuesta sintética. Sus 39 pruebas Django corresponden a una ejecución previa. | El registro identifica despliegues de Vercel. El SHA Git de esos despliegues queda sin confirmar. |
| [Verificación de cierre](pruebas.md) | 13 de diciembre de 2026 | 48 pruebas locales, compilación React y comprobaciones HTTP públicas repetidas. | Backend `5913ba34833fb0069f0d88c6f01cf447426f9232`, frontend `8d56d8c0239b66a2dbd4858e43a016f3921142dc`. Se probó el árbol local con las correcciones aplicadas sobre esos commits. |

El [diagrama SVG](arquitectura.svg) puede utilizarse en la presentación. El [README técnico](../../README.md#arquitectura) conserva el diagrama Mermaid.

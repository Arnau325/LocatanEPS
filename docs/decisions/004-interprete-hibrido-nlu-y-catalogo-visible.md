# ADR 004 — Catálogo 100 % visible (Logística e I+D) e intérprete híbrido de lenguaje natural

- **Fecha:** 2026-11-28
- **Estado:** Aprobado

## Contexto

Existían tres plantillas internas en `advisor.py` que volcaban pesos sobre `Modo libre` sin contar con un preset propio visible en los selectores del catálogo. Asimismo, el intérprete inicial de texto libre carecía de detección de negaciones, conversión de unidades coloquiales, alternativas para proyectos híbridos y alertas cuando el usuario solicita factores no medibles regionalmente.

## Decisiones adoptadas

1. **Eliminación de plantillas ocultas e incorporación formal de Logística e I+D al catálogo:**
   - Ninguna recomendación del intérprete utiliza pesos ocultos en código; todas las propuestas apuntan a perfiles y subtipos declarativos visibles en `config/profiles/`.
   - Se incorporan con los 15 apartados metodológicos completos y cuestionarios propios:
     - `logistics_hub` (Sector Industrial: Distribución continental / Cross-docking XXL, Última milla urbana y e-commerce, Logística frigorífica).
     - `rd_center` (Sector Tecnología e I+D: Ingeniería digital/software/IA y Laboratorio experimental/biotecnológico).

2. **Arquitectura híbrida para interpretación de lenguaje natural (`/api/v1/requirements/parse`):**
   - **Motor NLU determinista avanzado por defecto (sin clave externa):** análisis por cláusulas con manejo de negaciones/exclusiones, conversión de unidades (`kW`/`MW`/`GW`, `m²`/`ha`/`km²`, `l/s` y `m³/h` a `m³/día`, tiempos en minutos a umbrales de distancia), propuesta de hasta 2 alternativas cercanas y avisos explícitos (`unmeasurable_notices`) cuando el usuario menciona criterios no medibles a escala regional (ferrocarril, puerto, precio del suelo, fiscalidad, etc.).
   - **Integración opcional con Gemini API (`GEMINI_API_KEY` solo en servidor):** cuando existe clave configurada en entorno, utiliza generación estructurada validada estrictamente contra `Registry` y `resolve_profile`, haciendo fallback automático y transparente al motor determinista ante ausencia de clave, error de red o timeout.

3. **Interfaz con dos modos superiores («Elegir del catálogo» y «Describir proyecto»):**
   - El configurador separa claramente en la parte superior las pestañas **«Elegir del catálogo»** y **«Describir proyecto»**, ofreciendo en la segunda una vista previa completa de pesos, umbrales, exclusiones respetadas, alternativas conmutables con un clic y alertas de datos no medibles antes de cargar la configuración.

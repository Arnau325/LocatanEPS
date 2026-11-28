# ADR 003 — Presentación en acordeón de la ficha metodológica, overrides manuales y contexto en detalle regional

- **Fecha:** 2026-11-28
- **Estado:** Aprobado

## Decisiones de experiencia de usuario adoptadas

1. **Ficha metodológica integrada en acordeón en la barra lateral:**
   - Los 15 apartados del modelo empresarial (objetivo, necesidades operativas, requisitos imprescindibles y preferencias, justificación de pesos/hipótesis, indicadores no medibles con fuentes actuales y limitaciones metodológicas) se presentan mediante bloques desplegables (`<details>`) integrados directamente dentro de la barra lateral de configuración, sin abrir modales superpuestos.

2. **Convivencia entre cuestionario sectorial y «Ajuste experto» con overrides manuales:**
   - El cuestionario sectorial calcula en tiempo real los pesos y umbrales base del proyecto.
   - Si el usuario despliega «Ajuste experto» y modifica manualmente un slider de peso o un umbral obligatorio concreto, dicho retoque se conserva como override puntual (identificado visualmente como «Ajustado manualmente» con opción de restablecerlo al cálculo del cuestionario) aunque cambie otras respuestas del cuestionario.

3. **Contexto sectorial enriquecido en el panel de Detalle Regional:**
   - Se muestra explícitamente el perfil y subtipo activo en el encabezado y resultados.
   - En el panel derecho de detalle de una región se expone en cada criterio por qué influye en esa actividad concreta (`rationale`) y se incluye un bloque final con las **verificaciones locales e indicadores no medibles** que deben auditarse en parcela si la región pasa a lista corta.

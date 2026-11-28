# ADR 002 — Ampliación acotada de indicadores, matriz de subtipos y modo guiado

- **Fecha:** 2026-11-28
- **Estado:** Aprobado

## Contexto

Con los 13 indicadores originales de `main` no era posible diferenciar materialmente actividades con necesidades hídricas críticas (industria agroalimentaria, parques acuáticos), sensibilidad térmica opuesta (refrigeración libre en centros de datos frente a temporada cálida en ocio acuático) ni requisitos locales de superficie continua de parcela o caudal garantizado. Asimismo, era necesario definir cómo interactúan los cuestionarios sectoriales con los controles de pesos y dónde exponer los 15 apartados metodológicos de cada preset.

## Decisiones adoptadas

1. **Ampliación acotada y honesta de `config/metrics.yaml`:**
   - Se incorporan 3 indicadores regionales marcados explícitamente como `fixture_only` (`unmapped` en `config/mappings/locatan.yaml` hasta validación con fuentes reales):
     - `water_stress_index` (% extracción / recursos renovables, minimizar).
     - `mean_temperature_c` (°C temperatura media anual, minimizar cuando se busca eficiencia de *free cooling*).
     - `solar_pv_potential_kwh_kwp` (kWh/kWp anuales, maximizar para insolación estival o generación fotovoltaica in situ cuando el proyecto lo requiera).
   - Se incorporan 2 requisitos de emplazamiento (`scope: site`, `availability: unmapped`, verificación local obligatoria):
     - `parcel_area_ha` (superficie neta continua en hectáreas, incluyendo reserva de expansión).
     - `water_demand_m3_day` (caudal diario garantizado en m³/día).

2. **Matriz aprobada de perfiles y subtipos:**
   - `data_center`: (a) Hyperscale / Entrenamiento IA, (b) Edge / Colocation de baja latencia, (c) Cloud Regional / Corporativo.
   - `factory`: (a) Agroalimentaria y bebidas, (b) Química y procesos continuos, (c) Manufactura avanzada (automoción/electrónica/baterías), (d) Ensamblaje ligero y bienes de consumo.
   - `theme_park`: (a) Parque temático / de atracciones, (b) Parque acuático, (c) Resort vacacional integrado.
   - `custom`: Modo libre experto sobre todo el catálogo de indicadores.

3. **Interfaz en Modo Guiado principal con Ajuste Experto plegable:**
   - En los presets sectoriales se prioriza en la parte superior la selección de subtipo y el **cuestionario sectorial**, cuyas respuestas configuran determinísticamente requisitos mínimos y ponderaciones.
   - Los sliders individuales de pesos y umbrales manuales quedan disponibles dentro de una sección plegable **«Ajuste experto de requisitos y pesos»** (desplegada por defecto únicamente en `Modo libre`).

4. **Modelo empresarial de 15 apartados integrado en YAML, API y UI:**
   - Las justificaciones de pesos (incluyendo marcaje explícito de hipótesis iniciales pendientes de validación empírica), razones de localización por criterio, indicadores no medibles y limitaciones metodológicas se modelan en los YAML, se exponen en `/api/v1/profiles` y se presentan en la UI mediante descripciones contextuales y una ficha metodológica consultable.

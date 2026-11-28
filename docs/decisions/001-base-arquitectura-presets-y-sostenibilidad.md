# ADR 001 — Base de rama, enfoque de sostenibilidad y arquitectura de presets

- **Fecha:** 2026-11-28
- **Estado:** Aprobado

## Contexto

Durante la evolución paralela del repositorio surgieron dos enfoques:
1. `main` (`aa1435d`): incorpora soporte territorial para UE-27 + Noruega y niveles NUTS 2 / NUTS 3 con drill-down en el mapa, manteniendo el motor MCDA puro.
2. `origin/Arnau`: introdujo una política ambiental y renovable obligatoria universal (`mandatory_policy`, `environmental_policy.yaml`) y perfiles planos sin subtipos ni cuestionarios.

Las instrucciones actualizadas de desarrollo establecen eliminar cualquier política ambiental o de reserva renovable obligatoria universal, y priorizar la profundidad conceptual, especialización por subtipos y cuestionarios sectoriales de los presets.

## Decisiones adoptadas

1. **Rama de trabajo (`presets` desde `main`):**
   - Se crea la rama `presets` directamente a partir de `main` (`aa1435d`), preservando UE-27 + Noruega y NUTS 2/3 y evitando arrastrar las políticas ambientales obligatorias no compensables ni sus bloqueos de admisibilidad.
   - Los factores ambientales o energéticos (como riesgo de inundación, superficie protegida, disponibilidad hídrica o recurso solar) solo se emplean como criterios o requisitos empresariales ordinarios cuando están justificados operativamente para una actividad concreta.

2. **Alcance inicial del catálogo de presets:**
   - Profundizar los **3 perfiles troncales del MVP** con subtipos reales de actividad + **Modo libre**:
     - **Centro de datos** (con subtipos operativos diferenciados).
     - **Planta industrial / Fábrica** (diferenciando subsectores reales como agroalimentaria, química/procesos, manufactura discreta, electrointensiva).
     - **Ocio y Turismo de gran formato** (diferenciando parque temático, parque acuático, resort vacacional).
     - **Modo libre** para configuración experta sobre el catálogo completo de indicadores.

3. **Arquitectura declarativa de subtipos y cuestionarios sectoriales:**
   - Cada perfil principal se define en un archivo YAML que incluye sus metadatos empresariales completos, `subtypes` (overrides declarativos de pesos, criterios y restricciones permitidas) y `questionnaire` (preguntas sectoriales cuyas respuestas ajustan determinísticamente requisitos mínimos y ponderaciones).
   - La resolución de subtipo + respuestas del cuestionario produce criterios, pesos y `ConstraintInput` estándar, manteniendo intacto y desacoplado el motor determinista de scoring MCDA (`backend/app/domain/scoring.py`).

4. **Asesor de requisitos en texto libre (`/requirements/parse`) + Modo libre:**
   - Además de los cuestionarios sectoriales estructurados y del Modo libre manual, se incorpora el endpoint determinista `POST /api/v1/requirements/parse` como atajo opcional para sugerir perfil, subtipo, respuestas/pesos y restricciones a partir de una descripción del proyecto.

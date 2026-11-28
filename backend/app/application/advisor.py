"""Asesor inteligente de requisitos: interpreta descripciones libres y propone perfil, pesos y restricciones."""

import re
from dataclasses import dataclass

from app.application.contracts import RequirementProposal
from app.domain.models import ConstraintInput
from app.domain.profiles import Registry

# ---------------------------------------------------------------------------
# Señales de perfil — cada tupla es (keywords, bonus_puntos)
# Las keywords pueden ser cadenas simples o expresiones regex marcadas con "re:"
# ---------------------------------------------------------------------------

@dataclass
class _ProfileSignal:
    profile_id: str
    patterns: list[str]
    bonus: float = 1.0  # multiplicador adicional por match

_PROFILE_SIGNALS: list[_ProfileSignal] = [
    _ProfileSignal("battery_gigafactory", [
        "bater", "gigafact", "litio", "li-ion", "celdas", "celda", "katod",
        "quimica", "electroquim", "vehiculo electrico", "ve ", "bev", "coche electrico",
        "automocion electrica", "acumulacion energetica a gran escala",
    ], bonus=1.5),
    _ProfileSignal("data_center", [
        "centro de datos", "data center", "datacenter", "cpd", "servidores",
        "nube", "cloud", "infraestructura digital", "colocation", "colo",
        " ia,", " ia.", "inteligencia artificial", "gpu", "latencia", "rack",
        "computacion de alto rendimiento", "hpc",
    ], bonus=1.5),
    _ProfileSignal("solar_wind_farm", [
        "planta solar", "parque solar", "parque eolico", "fotovoltaic",
        "aerogenerador", "turbina eolica", "huerta solar", "generacion renovable",
        "planta de generacion", "energía eolica", "energia solar", "megawatio solar",
        "mw solar", "mw eolico", "autoconsumo colectivo", "ppa",
    ], bonus=1.5),
    _ProfileSignal("logistics_hub", [
        "logistica", "almacen", "almacenamiento", "distribucion", "mercancias",
        "camiones", "transporte de mercancias", "hub logistico", "cross-docking",
        "cross docking", "paletizacion", "bodega", "fulfillment", "last mile",
        "ultima milla", "cadena de suministro",
    ], bonus=1.4),
    _ProfileSignal("rd_center", [
        "i+d", "investigacion y desarrollo", "laboratorio", "biotecnolog",
        "universidad", "innovacion", "campus tecnologico", "spin-off",
        "startup tecnologico", "centro de excelencia", "ensayos clinicos",
        "prototipado", "piloto industrial", "deep tech",
    ], bonus=1.4),
    _ProfileSignal("resort_hotel", [
        "hotel", "resort", "hospedaje", "alojamiento turistico", "balneario",
        "spa", "complejo hotelero", "cadena hotelera", "habitaciones", "pernoctaciones",
        "turistas internacionales", "turismo de sol y playa", "turismo de lujo",
    ], bonus=1.4),
    _ProfileSignal("camping_rural", [
        "camping", "campismo", "autocaravana", "bungalow", "glamping",
        "turismo rural", "casa rural", "agroturismo", "ecoturismo",
        "naturaleza", "monte", "sierra", "entorno natural", "desconexion",
    ], bonus=1.3),
    _ProfileSignal("convention_center", [
        "congreso", "convencion", "conferencia", "ferial", "feria", "eventos",
        "auditorio", "palacio de congresos", "recinto ferial", "exposicion",
        "salon profesional", "eventos corporativos", "incentivos", "mice",
    ], bonus=1.4),
    _ProfileSignal("theme_park", [
        "parque tematico", "parque de atracciones", "atracciones", "ocio familiar",
        "parque acuatico", "visitantes", "entretenimiento", "tienda", "shows",
        "montanas rusas", "toboganes",
    ], bonus=1.3),
    _ProfileSignal("factory", [
        "fabrica", "planta industrial", "manufactura", "produccion en serie",
        "nave industrial", "industria", "linea de produccion", "maquinaria pesada",
        "ensamblaje", "transformacion industrial",
    ], bonus=1.2),
]

# ---------------------------------------------------------------------------
# Señales de métricas — qué keywords refuerzan qué métrica y cuánto
# (keywords, metric_id, boost_base, etiqueta_humana)
# ---------------------------------------------------------------------------

@dataclass
class _MetricSignal:
    keywords: list[str]
    metric_id: str
    boost: float
    label: str

_METRIC_SIGNALS: list[_MetricSignal] = [
    _MetricSignal(
        ["electric", "potencia", " mw", "subestacion", "red electrica", "conexion a red", "tensión", "kilovoltio", "kv"],
        "substation_distance_km", 35.0, "Alta demanda eléctrica: proximidad a subestación crítica"
    ),
    _MetricSignal(
        ["fibra", "conectividad", "latencia", "telecom", "datos", "banda ancha", "5g", "nodo de red", "internet de alta velocidad"],
        "broadband_coverage_pct", 35.0, "Conectividad digital de alta capacidad requerida"
    ),
    _MetricSignal(
        ["carretera", "autopista", "autovia", "acceso viario", "logistica", "camion", "transporte pesado", "acceso directo"],
        "road_access_distance_km", 30.0, "Acceso directo por vías principales imprescindible"
    ),
    _MetricSignal(
        ["aeropuerto", "vuelo", "carga aerea", "internacional", "conexion aerea", "pax"],
        "airport_distance_km", 28.0, "Proximidad a aeropuerto para movilidad internacional"
    ),
    _MetricSignal(
        ["talento", "ingenier", "tecnic", "universidad", "titulad", "cualificad", "personal especializado", "investigador"],
        "tertiary_education_pct", 30.0, "Talento técnico y universitario en el entorno"
    ),
    _MetricSignal(
        ["solar", "fotovoltaic", "renovable", "autoconsumo", "placas solares", "verde", "sostenib", "cero emisiones"],
        "solar_pv_potential_kwh_kwp", 28.0, "Generación solar fotovoltaica integrada en el proyecto"
    ),
    _MetricSignal(
        ["eolico", "viento", "aerogenerador", "turbina", "parque eolico"],
        "wind_power_density_wm2", 30.0, "Aprovechamiento del recurso eólico local"
    ),
    _MetricSignal(
        ["terreno", "parcela", "superficie", "hectareas", "ampliacion", "suelo extenso", "llano"],
        "flat_land_share_pct", 25.0, "Gran superficie de terreno llano necesaria"
    ),
    _MetricSignal(
        ["agua", "refrigeracion", "hidric", "consumo de agua", "rio", "acuifero", "suministro hidrico"],
        "water_stress_index", 28.0, "Disponibilidad hídrica: bajo estrés hídrico necesario"
    ),
    _MetricSignal(
        ["ciudad", "urbano", "clientes", "poblacion", "mercado local", "centro urbano", "acceso a usuarios"],
        "city_distance_km", 25.0, "Proximidad a núcleo urbano y mercado de consumidores"
    ),
    _MetricSignal(
        ["turismo", "pernoctaciones", "visitantes", "atractivo turistico", "destino"],
        "tourism_nights_year", 30.0, "Alta demanda turística en el destino"
    ),
    _MetricSignal(
        ["poblacion joven", "familias", "ninos", "jovenes", "publico infantil"],
        "population_0_19", 22.0, "Población joven como público objetivo principal"
    ),
    _MetricSignal(
        ["suelo renovable", "tierra renovable", "capacidad renovable"],
        "renewable_suitable_land_pct", 25.0, "Suelo disponible compatible con instalaciones renovables"
    ),
]

# ---------------------------------------------------------------------------
# Señales de constraints automáticos
# ---------------------------------------------------------------------------

@dataclass
class _ConstraintSignal:
    keywords: list[str]
    metric_id: str
    operator: str
    value: float
    description: str

_CONSTRAINT_SIGNALS: list[_ConstraintSignal] = [
    _ConstraintSignal(
        ["agua", "refrigeracion", "hidric", "consumo intensivo de agua"],
        "water_stress_index", "lte", 40.0,
        "Estrés hídrico estricto (≤40%) por consumo intensivo de agua"
    ),
    _ConstraintSignal(
        ["renovable", "solar", "eolico", "cero emisiones", "autoconsumo", "verde", "sostenib"],
        "renewable_suitable_land_pct", "gte", 15.0,
        "Disponibilidad mínima de suelo renovable (≥15%) para autoabastecimiento"
    ),
    _ConstraintSignal(
        ["aeropuerto", "internacional", "conexion aerea", "carga aerea"],
        "airport_distance_km", "lte", 80.0,
        "Aeropuerto a menos de 80 km (movilidad internacional)"
    ),
    _ConstraintSignal(
        ["banda ancha", "fibra", "latencia", "conectividad", "datos", "cloud"],
        "broadband_coverage_pct", "gte", 75.0,
        "Cobertura de banda ancha mínima del 75%"
    ),
    _ConstraintSignal(
        ["inundacion", "riesgo hidrologico", "zona inundable"],
        "flood_exposure_pct", "lte", 5.0,
        "Exposición a inundación muy baja (≤5%) por riesgo operacional"
    ),
    _ConstraintSignal(
        ["subestacion", "red electrica", "potencia", " mw", "tension alta"],
        "substation_distance_km", "lte", 8.0,
        "Subestación eléctrica a menos de 8 km por demanda de potencia"
    ),
    _ConstraintSignal(
        ["turismo", "pernoctaciones", "visitantes", "hotel", "resort"],
        "tourism_nights_year", "gte", 500000.0,
        "Destino con al menos 500.000 pernoctaciones/año"
    ),
    _ConstraintSignal(
        ["congreso", "convencion", "eventos", "ferial", "mice"],
        "broadband_coverage_pct", "gte", 85.0,
        "Cobertura de banda ancha ≥85% para eventos híbridos y retransmisiones"
    ),
]


def _normalize(text: str) -> str:
    return (
        text.lower()
        .translate(str.maketrans("áéíóúüñàèìòùâêîôûäëïöü", "aeiouunaeiouaeiouaeiou"))
        .replace("-", " ")
    )


def _score_profile(normalized: str, signal: _ProfileSignal) -> float:
    hits = sum(1 for kw in signal.patterns if kw in normalized)
    return hits * signal.bonus


def _extract_mw(normalized: str) -> float | None:
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*mw\b", normalized)
    if match:
        return float(match.group(1).replace(",", "."))
    return None


def parse_requirements(description: str, registry: Registry) -> RequirementProposal:
    normalized = _normalize(description)

    # 1. Seleccionar perfil con mayor puntuación
    scores: dict[str, float] = {}
    for signal in _PROFILE_SIGNALS:
        if signal.profile_id in registry.profiles:
            scores[signal.profile_id] = _score_profile(normalized, signal)

    best_profile_id = max(scores, key=lambda k: scores[k]) if scores else "custom"
    best_score = scores.get(best_profile_id, 0.0)

    # Si la puntuación es nula, caemos a 'custom' si existe
    if best_score == 0.0:
        best_profile_id = "custom" if "custom" in registry.profiles else next(iter(registry.profiles))

    profile = registry.profiles[best_profile_id]

    # 2. Pesos base del perfil
    weights: dict[str, float] = {c.metric_id: float(c.weight) for c in profile.criteria}

    # 3. Aplicar boosts de métricas
    detected_needs: list[str] = []
    boosted_metrics: set[str] = set()

    for sig in _METRIC_SIGNALS:
        if not any(kw in normalized for kw in sig.keywords):
            continue
        if sig.metric_id in weights:
            # Boost proporcional: aumenta el peso original en un % significativo
            original = weights[sig.metric_id]
            new_weight = original + sig.boost
            weights[sig.metric_id] = new_weight
            boosted_metrics.add(sig.metric_id)
            detected_needs.append(sig.label)
        elif sig.metric_id in {c.metric_id for c in profile.criteria}:
            detected_needs.append(sig.label)
        else:
            # La métrica no pertenece al perfil pero la necesidad fue detectada
            detected_needs.append(f"{sig.label} (considera cambiar de perfil)")

    # 4. Detectar MW explícito en el texto
    mw_value = _extract_mw(normalized)
    if mw_value is not None:
        detected_needs.append(f"Potencia eléctrica requerida: {mw_value:g} MW (verificación en parcela)")
        if "substation_distance_km" in weights:
            weights["substation_distance_km"] += 20.0
            boosted_metrics.add("substation_distance_km")

    # 5. Redondear pesos sin recortar ni renormalizar a 100 (el total puede superar 100)
    weights = {k: round(v, 1) for k, v in weights.items()}

    # 6. Constraints sugeridos
    suggested_constraints: list[ConstraintInput] = []
    allowed_map = {item.metric_id: item for item in profile.allowed_constraints}

    for csig in _CONSTRAINT_SIGNALS:
        if not any(kw in normalized for kw in csig.keywords):
            continue
        if csig.metric_id not in allowed_map:
            continue
        # Evitar duplicados en el mismo metric_id+operator
        already = any(
            c.metric_id == csig.metric_id and c.operator == csig.operator
            for c in suggested_constraints
        )
        if already:
            continue
        metric = registry.metrics.get(csig.metric_id)
        if metric is None:
            continue
        bounded = min(metric.valid_max, max(metric.valid_min, csig.value))
        suggested_constraints.append(
            ConstraintInput(metric_id=csig.metric_id, operator=csig.operator, value=bounded, unit=metric.unit)
        )
        detected_needs.append(csig.description)

    if not detected_needs:
        detected_needs.append(
            "No se detectaron necesidades específicas. Se aplica el perfil estándar. "
            "Prueba a describir el tipo de proyecto, actividad, consumo eléctrico o requisitos de acceso."
        )

    # 7. Garantías ambientales
    environmental_guarantees = [
        f"{registry.metrics[rule.metric_id].label} "
        f"({'≥' if rule.operator == 'gte' else '≤'} {rule.value:g} {rule.unit}): {rule.description}"
        for rule in registry.mandatory_policy
        if rule.metric_id in registry.metrics
    ]

    # 8. Resumen explicativo
    summary = (
        f"Perfil recomendado: «{profile.name}» (sector {profile.sector}). "
        f"{len(detected_needs)} necesidad(es) identificada(s), "
        f"{len(suggested_constraints)} restricción/ones sugerida(s). "
        f"{'Confianza alta en la clasificación.' if best_score >= 2 else 'Confianza media — amplía la descripción si no encaja.'}"
    )

    warnings = list(profile.warnings) + [
        "Propuesta generada automáticamente. Revisa y ajusta los pesos antes de ejecutar el análisis.",
    ]

    return RequirementProposal(
        recommended_profile_id=profile.id,
        recommended_profile_name=profile.name,
        detected_sector=profile.sector,
        summary=summary,
        detected_needs=detected_needs,
        suggested_weights=weights,
        suggested_constraints=suggested_constraints,
        environmental_guarantees=environmental_guarantees,
        warnings=warnings,
    )

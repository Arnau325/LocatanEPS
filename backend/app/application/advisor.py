"""Motor híbrido de interpretación de proyectos en lenguaje natural.

1. Motor NLU determinista avanzado (por defecto y respaldo garantizado):
   - Segmentación en cláusulas afirmativas y negativas (respeta exclusiones como «sin agua» o «sin aeropuerto»).
   - Conversión de unidades coloquiales (kW/MW/GW, m²/ha/km², l/s y m³/h a m³/día, tiempos en minutos a km).
   - Clasificación competitiva exclusivamente hacia perfiles y subtipos visibles del catálogo (cero plantillas ocultas).
   - Generación de alternativas cercanas y detección explícita de requisitos no medibles regionalmente.
2. Integración opcional con Gemini API (`GEMINI_API_KEY`):
   - Salida JSON estructurada validada estrictamente contra `Registry` y `resolve_profile`.
   - Fallback instantáneo y silencioso al motor determinista ante ausencia de clave, timeout o error.
"""

import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from app.application.contracts import AlternativePreset, RequirementProposal
from app.domain.models import ConstraintInput
from app.domain.profiles import Registry, resolve_profile

logger = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parents[3]
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


@dataclass(frozen=True)
class _TargetSignal:
    profile_id: str
    subtype_id: str | None
    keywords: tuple[str, ...]
    weight: float
    reason_template: str


# Todos los destinos referencian exclusivamente perfiles y subtipos visibles en `config/profiles/`
_TARGET_SIGNALS: tuple[_TargetSignal, ...] = (
    # Centros de datos
    _TargetSignal(
        "data_center",
        "hyperscale_ai",
        (
            "hyperscale",
            "hiperescala",
            "entrenamiento ia",
            "entrenamiento de ia",
            "modelos de ia",
            "cluster gpu",
            "gpu",
            "computacion masiva",
            "supercomputacion",
            "hpc",
            "campus de datos",
        ),
        2.4,
        "Alta demanda de cómputo intensivo / IA y escalabilidad eléctrica en campus.",
    ),
    _TargetSignal(
        "data_center",
        "colocation_edge",
        (
            "baja latencia",
            "colocation",
            "edge",
            "carrier neutral",
            "interconexion",
            "punto neutro",
            "ixp",
            "nodo metropolitano",
            "inferencia en tiempo real",
            "clientes corporativos cercanos",
        ),
        2.4,
        "Orientación a baja latencia metropolitana y densidad de interconexión.",
    ),
    _TargetSignal(
        "data_center",
        "regional_cloud",
        (
            "centro de datos",
            "data center",
            "datacenter",
            "cpd",
            "nube",
            "cloud",
            "servidores",
            "respaldo",
            "disaster recovery",
            "recuperacion ante desastres",
            "alojamiento ti",
        ),
        1.7,
        "Infraestructura de centro de datos con equilibrio entre energía, fibra y resiliencia.",
    ),
    # Planta industrial
    _TargetSignal(
        "factory",
        "food_beverage",
        (
            "agroaliment",
            "alimentaria",
            "alimentacion",
            "bebidas",
            "lactea",
            "carnica",
            "conservas",
            "embotelladora",
            "cervecera",
            "congelados",
            "procesado de alimentos",
            "panificadora",
            "matadero",
            "zumo",
            "aceite",
        ),
        2.4,
        "Transformación alimentaria/bebidas con criticidad higiénica, hídrica y viaria.",
    ),
    _TargetSignal(
        "factory",
        "chemical_process",
        (
            "quimica",
            "petroquimica",
            "electrolisis",
            "hidrogeno verde",
            "amoniaco",
            "fertilizantes",
            "polimeros",
            "resinas",
            "gases industriales",
            "proceso continuo",
            "seveso",
            "reactores",
            "refineria",
        ),
        2.4,
        "Proceso químico continuo intensivo en energía y seguridad hidrológica/ambiental.",
    ),
    _TargetSignal(
        "factory",
        "advanced_manufacturing",
        (
            "baterias",
            "gigafactoria",
            "gigafactory",
            "celdas de litio",
            "automocion",
            "vehiculo electrico",
            "semiconductores",
            "microelectronica",
            "electronica",
            "robotica",
            "aeroespacial",
            "bienes de equipo",
            "manufactura avanzada",
            "maquinaria de precision",
            "dispositivos medicos",
        ),
        2.2,
        "Manufactura automatizada de alto valor añadido intensiva en ingeniería, energía y cadenas JIT.",
    ),
    _TargetSignal(
        "factory",
        "light_assembly",
        (
            "ensamblaje",
            "montaje ligero",
            "bienes de consumo",
            "packaging",
            "envases",
            "embalajes",
            "mobiliario",
            "textil",
            "calzado",
            "confeccion",
            "carpinteria industrial",
            "fabrica",
            "planta industrial",
            "manufactura",
        ),
        1.4,
        "Operación de ensamblaje y manufactura ligera orientada a logística viaria y mano de obra.",
    ),
    # Centro logístico
    _TargetSignal(
        "logistics_hub",
        "last_mile_urban",
        (
            "ultima milla",
            "last mile",
            "reparto urbano",
            "reparto capilar",
            "entrega en el dia",
            "same day",
            "e-commerce urbano",
            "ecommerce",
            "paqueteria urbana",
            "furgonetas electricas",
        ),
        2.5,
        "Distribución capilar de última milla que requiere cercanía inmediata a grandes núcleos urbanos.",
    ),
    _TargetSignal(
        "logistics_hub",
        "cold_chain_logistics",
        (
            "logistica frigorifica",
            "almacen frigorifico",
            "nave frigorifica",
            "cadena de frio",
            "camaras de congelacion",
            "congelado logistico",
            "distribucion refrigerada",
            "almacenamiento a temperatura controlada",
        ),
        2.5,
        "Almacenamiento y distribución a temperatura controlada con alta exigencia eléctrica y viaria.",
    ),
    _TargetSignal(
        "logistics_hub",
        "regional_distribution",
        (
            "centro logistico",
            "hub logistico",
            "plataforma logistica",
            "cross-docking",
            "cross docking",
            "almacen regulador",
            "centro de distribucion",
            "nave logistica",
            "operador logistico",
            "3pl",
            "fulfillment",
            "mercancias",
        ),
        2.1,
        "Plataforma logística de consolidación y distribución terrestre de gran formato.",
    ),
    # Centro de I+D
    _TargetSignal(
        "rd_center",
        "biotech_experimental_lab",
        (
            "biotecnolog",
            "laboratorio",
            "biofarma",
            "farmaceutico",
            "ensayos",
            "planta piloto",
            "sala limpia experimental",
            "sala blanca experimental",
            "nuevos materiales",
            "quimica fina",
            "prototipado fisico",
            "biobanco",
        ),
        2.4,
        "Investigación experimental / biotecnológica que combina talento científico con suministros físicos críticos.",
    ),
    _TargetSignal(
        "rd_center",
        "software_digital_rd",
        (
            "centro de i+d",
            "i+d+i",
            "i+d",
            "investigacion y desarrollo",
            "hub tecnologico",
            "centro de desarrollo de software",
            "centro de excelencia digital",
            "ingenieria de software",
            "ciberseguridad",
            "innovacion digital",
            "campus tecnologico",
        ),
        2.2,
        "Centro de ingeniería digital e I+D intensivo en talento universitario y conectividad internacional.",
    ),
    # Ocio y turismo
    _TargetSignal(
        "theme_park",
        "water_park",
        (
            "parque acuatico",
            "acuatico",
            "toboganes de agua",
            "piscina de olas",
            "aquapark",
            "ocio acuatico",
        ),
        2.5,
        "Instalación acuática dependiente de insolación estival, turismo vacacional y seguridad hídrica.",
    ),
    _TargetSignal(
        "theme_park",
        "destination_resort",
        (
            "resort",
            "complejo hotelero",
            "hotel vacacional",
            "hotel de lujo",
            "eco-resort",
            "complejo turistico",
            "balneario",
            "destino vacacional",
        ),
        2.3,
        "Complejo alojativo vacacional orientado a destinos consolidados con acceso aeroportuario.",
    ),
    _TargetSignal(
        "theme_park",
        "amusement_park",
        (
            "parque tematico",
            "parque de atracciones",
            "atracciones mecanicas",
            "montanas rusas",
            "ocio familiar",
            "recinto tematico",
        ),
        2.2,
        "Recinto temático de gran formato sustentado por demografía familiar residente y flujo turístico.",
    ),
)

_UNMEASURABLE_PATTERNS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("ferrocarril", "ferroviari", "tren de mercancias", "via ferrea", "puerto seco", "intermodal"),
        "Acceso ferroviario de mercancías / puerto seco: no medido en las estadísticas regionales actuales; verificar conexión a terminales intermodales y red TEN-T en parcela.",
    ),
    (
        ("puerto maritimo", "puerto comercial", "transporte maritimo", "barco", "contenedores maritimos", "muelle portuario"),
        "Proximidad a puertos marítimos comerciales: no incluida en el registro regional actual; contrastar distancia viaria a autoridades portuarias.",
    ),
    (
        ("precio del suelo", "suelo barato", "terreno economico", "coste del terreno", "eur/m2", "€/m2", "alquiler barato"),
        "Precio de suelo o alquiler industrial (€/m²): no existen series abiertas homogéneas a escala NUTS; consultar oferta inmologística y catálogos de suelo público locales.",
    ),
    (
        ("salarios bajos", "coste laboral", "mano de obra barata", "sueldos competitivos"),
        "Costes salariales sectoriales: el modelo mide volumen demográfico y nivel educativo, pero no convenios ni costes laborales por hora.",
    ),
    (
        ("subvencion", "incentivos fiscales", "impuestos bajos", "ayudas publicas", "deduccion fiscal", "zona franca"),
        "Incentivos fiscales y subvenciones regionales: requieren análisis tributario y de concurrencia competitiva específico por país/comunidad autónoma.",
    ),
    (
        ("gasoducto", "gas natural", "red de gas", "hidrogenoducto"),
        "Acometida de gas natural / ductos industriales: debe verificarse directamente con el operador gasista en el polígono preseleccionado.",
    ),
    (
        ("milisegundos", " ms ", "ixp", "cable submarino", "fibra oscura"),
        "Latencia óptica exacta (ms) y rutas de fibra oscura: el indicador regional mide banda ancha general; auditar trazados de carriers Tier-1 hacia IXP.",
    ),
)

_NEGATION_PREFIXES: tuple[str, ...] = (
    "sin ",
    "no ",
    "ni ",
    "nunca ",
    "evitar ",
    "evitando ",
    "prescindir ",
    "prescindiendo ",
    "ignora ",
    "ignorar ",
    "ignorando ",
    "descarta ",
    "descartar ",
    "descartando ",
    "omite ",
    "omitir ",
    "omitiendo ",
    "cero consumo ",
    "nulo consumo ",
    "bajo consumo de ",
    "independiente de ",
    "da igual ",
    "no importa ",
    "irrelevante ",
)

_METRIC_FOCUS_SIGNALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("flat_land_share_pct", ("llan", "plan", "pendiente suave", "topografia suave", "sin desnivel")),
    ("substation_distance_km", ("subestacion", "red electrica", "alta tension", "media tension", "acometida electrica")),
    ("broadband_coverage_pct", ("fibra", "banda ancha", "conectividad digital", "telecomunicaciones", "internet")),
    ("tertiary_education_pct", ("educacion superior", "universitari", "titulados", "talento", "cualificad", "ingenier")),
    ("population_total", ("poblacion", "gente de la zona", "habitantes", "residentes", "demografi", "mano de obra")),
    ("population_0_19", ("poblacion joven", "infantil", "juvenil", "escolar", "familias con ninos")),
    ("road_access_distance_km", ("autovia", "autopista", "carretera", "red viaria", "acceso viario")),
    ("airport_distance_km", ("aeropuerto", "vuelos", "conexion aerea", "terminal aerea")),
    ("city_distance_km", ("ciudad", "nucleo urbano", "area metropolitana", "entorno urbano")),
    ("flood_exposure_pct", ("inundacion", "inundable", "riesgo fluvial", "avenidas")),
    ("protected_land_share_pct", ("espacios protegidos", "zona protegida", "natura 2000", "proteccion ambiental")),
    ("water_stress_index", ("estres hidrico", "disponibilidad de agua", "recursos hidricos", "cuenca")),
    ("mean_temperature_c", ("temperatura", "clima fresco", "clima frio", "free cooling")),
    ("solar_pv_potential_kwh_kwp", ("solar", "fotovoltaic", "irradiacion", "insolacion", "horas de sol")),
    ("tourism_nights_year", ("turismo", "turistic", "pernoctaciones", "visitantes", "vacacional")),
)

_EXCLUSIVE_FOCUS_MARKERS: tuple[str, ...] = (
    "lo unico relevante",
    "unico relevante",
    "lo unico que importa",
    "lo unico importante",
    "exclusivamente importa",
    "solo importa",
    "unicamente importa",
    "solo me interesa",
    "unicamente relevante",
    "criterio unico",
    "unico criterio",
)


def _normalize(text: str) -> str:
    lowered = text.lower()
    decomposed = unicodedata.normalize("NFD", lowered)
    cleaned = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", cleaned).strip()


def _split_clauses(normalized: str) -> tuple[list[str], list[str]]:
    """Separa cláusulas afirmativas de cláusulas negadas/excluyentes."""
    chunks = re.split(
        r"(?:\.(?=\s|$)|[,;\n])+|\b(?:pero|aunque|sin embargo|no obstante|excepto|salvo)\b",
        normalized,
    )
    affirmative: list[str] = []
    negated: list[str] = []

    for raw_chunk in chunks:
        chunk = raw_chunk.strip(" ,")
        if not chunk:
            continue
        # Subdividir si dentro de una frase aparece " sin <algo>", " no necesita <algo>" o " ignora/descarta/omite <algo>"
        subparts = re.split(
            r"\b(?=(?:sin\s+(?:consumo|uso|necesidad|dependencia|requerir|placas|aeropuerto|agua|subestacion|red))|(?:no\s+(?:necesit\w*|requier\w*|precis\w*|us\w*|consum\w*|depend\w*|import\w*))|(?:ignor\w*\s+)|(?:descart\w*\s+)|(?:omit\w*\s+)|(?:prescind\w*\s+))",
            chunk,
        )
        for part in subparts:
            piece = part.strip(" ,")
            if not piece:
                continue
            # "¡Sin riesgo de inundación!" / "evitar inundaciones" es una exigencia positiva de seguridad, no descartar flood_exposure_pct
            is_safety_demand = any(
                k in piece for k in ("riesgo de inundacion", "zonas inundables", "inundaciones", "sequia", "cortes")
            )
            if not is_safety_demand and piece.startswith(_NEGATION_PREFIXES):
                negated.append(piece)
            else:
                affirmative.append(piece)

    return affirmative, negated


def _extract_power_mw(text: str) -> tuple[float | None, str | None]:
    gw = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:gw|gigavatios?)\b", text)
    if gw:
        val = float(gw.group(1).replace(",", ".")) * 1000.0
        return val, f"Potencia eléctrica convertida ({gw.group(0).strip()} → {val:g} MW)"
    mw = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:mw|megavatios?)\b", text)
    if mw:
        val = float(mw.group(1).replace(",", "."))
        return val, f"Potencia eléctrica firme detectada: {val:g} MW"
    kw = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:kw|kilovatios?)\b", text)
    if kw:
        raw = float(kw.group(1).replace(",", "."))
        val = round(raw / 1000.0, 3)
        if val >= 0.1:
            return val, f"Potencia eléctrica convertida ({raw:g} kW → {val:g} MW)"
    return None, None


def _extract_area_ha(text: str) -> tuple[float | None, str | None]:
    km2 = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:km2|kilometros cuadrados)\b", text)
    if km2:
        val = float(km2.group(1).replace(",", ".")) * 100.0
        return val, f"Superficie convertida ({km2.group(0).strip()} → {val:g} ha)"
    ha = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:ha|hectareas?)\b", text)
    if ha:
        val = float(ha.group(1).replace(",", "."))
        return val, f"Superficie continua requerida: {val:g} ha"
    m2 = re.search(r"(\d+(?:[.,]\d+)?(?:\.\d{3})?)\s*(?:m2|metros cuadrados)\b", text)
    if m2:
        raw_str = m2.group(1).replace(".", "").replace(",", ".") if m2.group(1).count(".") == 1 and len(m2.group(1).split(".")[1]) == 3 else m2.group(1).replace(",", ".")
        raw = float(raw_str)
        if raw >= 1000:
            val = round(raw / 10000.0, 2)
            return val, f"Superficie convertida ({raw:g} m² → {val:g} ha)"
    return None, None


def _extract_water_m3_day(text: str) -> tuple[float | None, str | None]:
    m3d = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m3/dia|m3 diarios|metros cubicos diarios|metros cubicos al dia)\b", text)
    if m3d:
        val = float(m3d.group(1).replace(",", "."))
        return val, f"Caudal hídrico diario detectado: {val:g} m³/día"
    lps = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:l/s|litros por segundo|litros/segundo)\b", text)
    if lps:
        raw = float(lps.group(1).replace(",", "."))
        val = round(raw * 86.4, 1)
        return val, f"Caudal convertido ({raw:g} l/s → {val:g} m³/día)"
    m3h = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m3/h|m3 por hora|metros cubicos por hora)\b", text)
    if m3h:
        raw = float(m3h.group(1).replace(",", "."))
        val = round(raw * 24.0, 1)
        return val, f"Caudal convertido ({raw:g} m³/h → {val:g} m³/día)"
    return None, None


def _extract_distance_limit(text: str, target_words: str, km_per_min: float = 1.0) -> tuple[float | None, str | None]:
    km_pat = rf"(?:menos de|maximo|max\.?|<=?|a\s+no\s+mas\s+de)\s*(\d+(?:[.,]\d+)?)\s*km\s+(?:de\s+(?:un[ao]?\s+)?)?(?:{target_words})"
    m_km = re.search(km_pat, text)
    if m_km:
        val = float(m_km.group(1).replace(",", "."))
        return val, f"Umbral de distancia detectado: ≤ {val:g} km"

    min_pat = rf"(?:menos de|maximo|max\.?|<=?|a\s+no\s+mas\s+de)\s*(\d+(?:[.,]\d+)?)\s*(?:min|minutos)\s+(?:de\s+(?:un[ao]?\s+)?)?(?:{target_words})"
    m_min = re.search(min_pat, text)
    if m_min:
        mins = float(m_min.group(1).replace(",", "."))
        est_km = max(5.0, round(mins * km_per_min))
        return est_km, f"Tiempo de acceso ({mins:g} min) traducido a umbral regional orientativo: ≤ {est_km:g} km"

    return None, None


def _build_configuration_for_target(
    profile_id: str,
    subtype_id: str | None,
    affirmative_text: str,
    negated_text: str,
    registry: Registry,
) -> tuple[dict[str, str | float], dict[str, float], list[ConstraintInput], list[str], list[str]]:
    profile = registry.profiles[profile_id]
    answers: dict[str, str | float] = {}
    needs: list[str] = []
    exclusions: list[str] = []

    negates_water = any(k in negated_text for k in ("agua", "hidric", "evaporativ", "torres"))
    negates_airport = any(k in negated_text for k in ("aeropuerto", "vuelos", "carga aerea", "avion"))
    negates_solar = any(k in negated_text for k in ("solar", "fotovoltaic", "autoconsumo", "placas"))
    negates_grid = any(
        k in negated_text
        for k in ("red electrica", "subestacion", "alta tension", "media tension", "acometida electrica", "capacidad electrica")
    )
    negates_road = any(k in negated_text for k in ("autovia", "autopista", "carretera", "red viaria", "acceso viario"))
    negates_broadband = any(k in negated_text for k in ("fibra", "banda ancha", "conectividad", "telecomunicaciones"))

    if negates_water:
        exclusions.append("Sin consumo relevante de agua: se desactiva prioridad hídrica y refrigeración húmeda.")
    if negates_airport:
        exclusions.append("Sin dependencia aeroportuaria: se anula el peso de aeropuertos y límites aéreos.")
    if negates_solar:
        exclusions.append("Sin generación solar in situ: el potencial fotovoltaico permanece con peso 0.")
    if negates_grid:
        exclusions.append("Red eléctrica excluida: se anula el peso de proximidad a subestaciones y requisitos eléctricos.")
    if negates_road:
        exclusions.append("Red viaria excluida: se anula el peso de distancia a carreteras principales.")
    if negates_broadband:
        exclusions.append("Conectividad digital excluida: se anula el peso de cobertura de banda ancha.")

    mw_val, mw_note = (None, None) if negates_grid else _extract_power_mw(affirmative_text)
    ha_val, ha_note = _extract_area_ha(affirmative_text)
    water_val, water_note = (None, None) if negates_water else _extract_water_m3_day(affirmative_text)

    road_km, road_note = _extract_distance_limit(affirmative_text, r"autovia|autopista|carretera|via principal", 1.0)
    air_km, air_note = (
        (None, None)
        if negates_airport
        else _extract_distance_limit(affirmative_text, r"aeropuerto|terminal aerea", 1.1)
    )
    city_km, city_note = _extract_distance_limit(affirmative_text, r"ciudad|nucleo urbano|area metropolitana|capital", 0.9)

    has_solar = not negates_solar and any(
        k in affirmative_text for k in ("solar", "fotovoltaic", "autoconsumo", "ppa local", "ppa fisico", "cubierta solar")
    )
    has_jit = any(
        k in affirmative_text for k in ("just in time", "just-in-time", "jit", "secuenciado", "alta rotacion", "salida directa a autovia")
    )
    has_air = not negates_airport and (
        air_km is not None
        or any(k in affirmative_text for k in ("aeropuerto", "internacional", "vuelos", "carga aerea", "courier aereo"))
    )
    strict_flood = any(
        k in affirmative_text for k in ("cero riesgo de inundacion", "sin riesgo de inundacion", "fuera de zona inundable", "evitar inundaciones")
    )

    if profile_id == "data_center":
        if mw_val is not None:
            answers["power_capacity_mw"] = min(2000.0, max(0.5, mw_val))
            if mw_note:
                needs.append(mw_note)
        if ha_val is not None:
            answers["parcel_size_ha"] = min(1000.0, max(0.5, ha_val))
            if ha_note:
                needs.append(ha_note)
        if negates_water or any(k in affirmative_text for k in ("circuito cerrado", "refrigeracion seca", "inmersion", "liquida directa")):
            answers["cooling_technology"] = "closed_loop_dry"
        elif any(k in affirmative_text for k in ("evaporativ", "torres abiertas")):
            answers["cooling_technology"] = "evaporative_towers"
            needs.append("Refrigeración evaporativa: activado filtro y peso de bajo estrés hídrico")
        elif any(k in affirmative_text for k in ("adiabatic", "hibrid")) or water_val is not None:
            answers["cooling_technology"] = "adiabatic_hybrid"
            needs.append("Refrigeración adiabática híbrida: sensibilidad moderada al estrés hídrico")
        if has_solar:
            answers["energy_sourcing"] = "onsite_solar_ppa"
            needs.append("Estrategia energética con planta solar colindante / PPA físico")

    elif profile_id == "factory":
        if mw_val is not None:
            answers["power_demand_mw"] = min(1000.0, max(0.2, mw_val))
            if mw_note:
                needs.append(mw_note)
        if water_val is not None and subtype_id in {"food_beverage", "chemical_process", "advanced_manufacturing"}:
            answers["water_consumption_m3_day"] = min(200000.0, max(10.0, water_val))
            if water_note:
                needs.append(water_note)
        if ha_val is not None:
            answers["site_footprint_ha"] = min(2000.0, max(0.5, ha_val))
            if ha_note:
                needs.append(ha_note)
        if has_jit:
            answers["logistics_urgency"] = "just_in_time_corridor"
            needs.append("Cadena logística Just-in-Time con exigencia de autovía inmediata")
        elif has_air:
            answers["logistics_urgency"] = "international_air_freight"
            needs.append("Conexión aeroportuaria para componentes críticos o equipos globales")
        if has_solar:
            answers["onsite_renewables"] = "rooftop_or_ppa"
            needs.append("Autoconsumo fotovoltaico industrial activado")

    elif profile_id == "logistics_hub":
        if ha_val is not None:
            answers["logistics_parcel_ha"] = min(1000.0, max(0.5, ha_val))
            if ha_note:
                needs.append(ha_note)
        if mw_val is not None:
            answers["fleet_and_automation_mw"] = min(500.0, max(0.2, mw_val))
            if mw_note:
                needs.append(mw_note)
        if has_air:
            answers["air_cargo_integration"] = "express_air_hub"
            needs.append("Operativa vinculada a carga aérea / paquetería exprés (≤ 50 km)")
        if has_solar:
            answers["rooftop_solar_fleet"] = "solar_rooftop_active"
            needs.append("Cubierta solar fotovoltaica para alimentar cámaras o flota eléctrica")

    elif profile_id == "rd_center":
        if any(k in affirmative_text for k in ("doctor", "phd", "investigadores senior", "deep tech", "excelencia cientifica")):
            answers["talent_criticality"] = "deep_science_phd"
            needs.append("Exigencia elevada de doctores e investigadores sénior (educación terciaria ≥ 32 %)")
        if mw_val is not None:
            answers["lab_power_mw"] = min(200.0, max(0.2, mw_val))
            if mw_note:
                needs.append(mw_note)
        if ha_val is not None:
            answers["campus_footprint_ha"] = min(500.0, max(0.2, ha_val))
            if ha_note:
                needs.append(ha_note)
        if subtype_id == "biotech_experimental_lab" and not negates_water and (
            water_val is not None or any(k in affirmative_text for k in ("agua ultrapura", "fermentacion", "biorreactor", "humedo"))
        ):
            answers["wet_lab_water"] = "ultrapure_pilot_water"
            needs.append("Laboratorio con demanda de agua ultrapura / biorreactores")

    elif profile_id == "theme_park":
        if ha_val is not None:
            answers["project_area_ha"] = min(2000.0, max(1.0, ha_val))
            if ha_note:
                needs.append(ha_note)
        if has_air:
            answers["visitor_origin_focus"] = "international_fly_in"
            answers["max_airport_transfer"] = "under_60_km"
            needs.append("Público vacacional nacional/internacional con llegada aérea")
        elif any(k in affirmative_text for k in ("familiar", "escolar", "pase anual", "residentes", "excursion de dia")):
            answers["visitor_origin_focus"] = "resident_day_trip"
            needs.append("Enfoque en familias residentes y visitas recurrentes de día")
        if not negates_water and any(k in affirmative_text for k in ("olas", "laguna", "acuatic", "toboganes de agua", "spa")):
            answers["water_intensity"] = "large_lagoons_aquatic"
            needs.append("Láminas de agua recreativas: prioridad a cuencas con estrés hídrico ≤ 40 %")

    resolved = resolve_profile(profile, registry.metrics, subtype_id=subtype_id, answers=answers)
    weights = dict(resolved.weights)
    constraints_by_key: dict[tuple[str, str], ConstraintInput] = {
        (c.metric_id, c.operator): c for c in resolved.derived_constraints
    }
    allowed_map = {c.metric_id: c for c in resolved.profile.allowed_constraints}

    # Aplicar exclusiones explícitas sobre pesos siempre que no dejen todos los criterios a 0
    if negates_water and "water_stress_index" in weights:
        if any(v > 0 for k, v in weights.items() if k != "water_stress_index"):
            weights["water_stress_index"] = 0.0
        constraints_by_key.pop(("water_stress_index", "lte"), None)
        constraints_by_key.pop(("water_demand_m3_day", "gte"), None)

    if negates_airport and "airport_distance_km" in weights:
        if any(v > 0 for k, v in weights.items() if k != "airport_distance_km"):
            weights["airport_distance_km"] = 0.0
        constraints_by_key.pop(("airport_distance_km", "lte"), None)

    if (
        negates_solar
        and "solar_pv_potential_kwh_kwp" in weights
        and any(v > 0 for k, v in weights.items() if k != "solar_pv_potential_kwh_kwp")
    ):
        weights["solar_pv_potential_kwh_kwp"] = 0.0

    if negates_grid:
        if "substation_distance_km" in weights and any(v > 0 for k, v in weights.items() if k != "substation_distance_km"):
            weights["substation_distance_km"] = 0.0
        constraints_by_key.pop(("grid_demand_capacity_mw", "gte"), None)
        constraints_by_key.pop(("substation_distance_km", "lte"), None)

    if negates_road and "road_access_distance_km" in weights:
        if any(v > 0 for k, v in weights.items() if k != "road_access_distance_km"):
            weights["road_access_distance_km"] = 0.0
        constraints_by_key.pop(("road_access_distance_km", "lte"), None)

    if negates_broadband and "broadband_coverage_pct" in weights:
        if any(v > 0 for k, v in weights.items() if k != "broadband_coverage_pct"):
            weights["broadband_coverage_pct"] = 0.0
        constraints_by_key.pop(("broadband_coverage_pct", "gte"), None)

    # Detección de foco exclusivo ("lo único relevante es...") sobre métricas disponibles en este perfil
    has_exclusive_focus = any(marker in affirmative_text for marker in _EXCLUSIVE_FOCUS_MARKERS)
    focused_metrics = [
        m_id
        for m_id, kws in _METRIC_FOCUS_SIGNALS
        if m_id in weights and any(kw in affirmative_text for kw in kws)
    ]
    if has_exclusive_focus and focused_metrics:
        share = round(100.0 / len(focused_metrics), 1)
        for k in list(weights):
            weights[k] = share if k in focused_metrics else 0.0
        focus_labels = ", ".join(registry.metrics[m].label for m in focused_metrics if m in registry.metrics)
        needs.append(f"Prioridad exclusiva aplicada sobre: {focus_labels}")

    # Umbrales explícitos de distancia/tiempo o seguridad mencionados en el texto
    def _try_add_constraint(metric_id: str, op: str, val: float | None, note: str | None) -> None:
        if val is None or metric_id not in allowed_map:
            return
        cdef = allowed_map[metric_id]
        metric = registry.metrics[metric_id]
        if op in cdef.operators:
            bounded = min(metric.valid_max, max(metric.valid_min, val))
            constraints_by_key[(metric_id, op)] = ConstraintInput(
                metric_id=metric_id, operator=op, value=bounded, unit=metric.unit
            )
            if note:
                needs.append(f"{metric.label}: {note}")

    _try_add_constraint("road_access_distance_km", "lte", road_km, road_note)
    _try_add_constraint("airport_distance_km", "lte", air_km, air_note)
    _try_add_constraint("city_distance_km", "lte", city_km, city_note)
    if strict_flood:
        _try_add_constraint("flood_exposure_pct", "lte", 5.0, "Exigencia estricta frente a inundabilidad (≤ 5 %)")

    # En Modo libre ('custom'), activar pesos explícitamente mencionados en el texto sin plantillas ocultas
    if profile_id == "custom":
        if mw_val is not None and not negates_grid:
            _try_add_constraint("grid_demand_capacity_mw", "gte", mw_val, mw_note)
        if ha_val is not None:
            _try_add_constraint("parcel_area_ha", "gte", ha_val, ha_note)
        if water_val is not None:
            _try_add_constraint("water_demand_m3_day", "gte", water_val, water_note)
        if not has_exclusive_focus and focused_metrics:
            share = round(100.0 / len(focused_metrics), 1)
            for k in list(weights):
                weights[k] = share if k in focused_metrics else 0.0
        elif has_solar and "solar_pv_potential_kwh_kwp" in weights:
            weights["solar_pv_potential_kwh_kwp"] = 25.0
            needs.append("Activado criterio de potencial solar en Modo libre")

    return (
        answers,
        {k: round(v, 1) for k, v in weights.items()},
        list(constraints_by_key.values()),
        list(dict.fromkeys(needs)),
        exclusions,
    )


def _deterministic_parse(description: str, registry: Registry) -> RequirementProposal:
    norm = _normalize(description)
    affirmative_clauses, negated_clauses = _split_clauses(norm)
    affirmative_text = " . ".join(affirmative_clauses) if affirmative_clauses else norm
    negated_text = " . ".join(negated_clauses)

    # 1. Puntuación de todos los destinos visibles del catálogo sobre cláusulas afirmativas
    scored: dict[tuple[str, str | None], tuple[float, str]] = {}
    for sig in _TARGET_SIGNALS:
        if sig.profile_id not in registry.profiles:
            continue
        hits = sum(1 for kw in sig.keywords if kw in affirmative_text)
        if hits > 0:
            # Penalizar water_park si niega explícitamente agua
            if sig.subtype_id == "water_park" and "agua" in negated_text:
                continue
            key = (sig.profile_id, sig.subtype_id)
            prev_score, prev_reason = scored.get(key, (0.0, sig.reason_template))
            scored[key] = (prev_score + hits * sig.weight, prev_reason)

    mw_val, _ = _extract_power_mw(affirmative_text)

    ranked_targets = sorted(scored.items(), key=lambda item: item[1][0], reverse=True)

    if ranked_targets:
        (profile_id, subtype_id), (top_score, top_reason) = ranked_targets[0]
        if profile_id == "data_center" and subtype_id == "regional_cloud" and mw_val is not None and mw_val >= 50:
            subtype_id = "hyperscale_ai"
            top_reason = "Demanda eléctrica ≥ 50 MW reclasificada automáticamente a Campus Hyperscale / IA."
        confidence = "high" if top_score >= 3.8 else "medium"
    else:
        profile_id = "custom" if "custom" in registry.profiles else next(iter(registry.profiles))
        subtype_id = registry.profiles[profile_id].default_subtype_id
        top_reason = "Descripción abierta o multisectorial: se habilita Modo libre con todos los indicadores disponibles."
        confidence = "low"

    # Si el usuario pide prioridades exclusivas sobre métricas ajenas al perfil sectorial (ej. población en un CPD), promover Modo libre
    has_exclusive_focus = any(marker in affirmative_text for marker in _EXCLUSIVE_FOCUS_MARKERS)
    all_requested_metrics = [
        m_id for m_id, kws in _METRIC_FOCUS_SIGNALS if any(kw in affirmative_text for kw in kws)
    ]
    if has_exclusive_focus and all_requested_metrics and profile_id != "custom" and "custom" in registry.profiles:
        cand_profile = registry.profiles[profile_id]
        cand_sub = next((s for s in cand_profile.subtypes if s.id == subtype_id), None)
        cand_criteria = {c.metric_id for c in (cand_sub.criteria if cand_sub else cand_profile.criteria)}
        missing_in_preset = [m for m in all_requested_metrics if m not in cand_criteria]
        if missing_in_preset:
            ranked_targets.insert(0, ((profile_id, subtype_id), (3.0, top_reason)))
            profile_id = "custom"
            subtype_id = None
            missing_labels = ", ".join(registry.metrics[m].label for m in missing_in_preset if m in registry.metrics)
            top_reason = (
                f"Se activa Modo libre para poder ponderar conjuntamente criterios fuera del preset sectorial ({missing_labels})."
            )
            confidence = "high"

    profile = registry.profiles[profile_id]
    subtype_obj = next((s for s in profile.subtypes if s.id == subtype_id), None)
    subtype_name = subtype_obj.name if subtype_obj else None

    answers, weights, constraints, needs, exclusions = _build_configuration_for_target(
        profile_id, subtype_id, affirmative_text, negated_text, registry
    )

    if not needs:
        label_target = f"{profile.name} · {subtype_name}" if subtype_name else profile.name
        needs.append(f"Modelo sectorial aplicado: {label_target} ({top_reason})")
    else:
        needs.insert(0, top_reason)

    # 2. Avisos de requisitos no medibles mencionados en el texto completo
    unmeasurable_notices = [
        notice
        for keywords, notice in _UNMEASURABLE_PATTERNS
        if any(kw in norm for kw in keywords)
    ]

    # 3. Hasta 2 alternativas cercanas del catálogo visible
    alternatives: list[AlternativePreset] = []
    seen_targets = {(profile_id, subtype_id)}
    for (alt_pid, alt_sid), (_alt_score, alt_reason) in ranked_targets[1:]:
        if (alt_pid, alt_sid) in seen_targets:
            continue
        seen_targets.add((alt_pid, alt_sid))
        alt_profile = registry.profiles[alt_pid]
        alt_sub_obj = next((s for s in alt_profile.subtypes if s.id == alt_sid), None)
        alt_ans, alt_weights, alt_constraints, _, _ = _build_configuration_for_target(
            alt_pid, alt_sid, affirmative_text, negated_text, registry
        )
        alternatives.append(
            AlternativePreset(
                profile_id=alt_pid,
                profile_name=alt_profile.name,
                subtype_id=alt_sid,
                subtype_name=alt_sub_obj.name if alt_sub_obj else None,
                sector=alt_profile.sector,
                fit_reason=alt_reason,
                suggested_answers=alt_ans,
                suggested_weights=alt_weights,
                suggested_constraints=alt_constraints,
            )
        )
        if len(alternatives) == 2:
            break

    # Si solo hubo 1 candidato pero el perfil tiene otros subtipos, ofrecer el subtipo hermano más relevante o Modo libre
    if not alternatives and profile_id != "custom" and "custom" in registry.profiles:
        custom_prof = registry.profiles["custom"]
        c_ans, c_weights, c_constraints, _, _ = _build_configuration_for_target(
            "custom", None, affirmative_text, negated_text, registry
        )
        alternatives.append(
            AlternativePreset(
                profile_id="custom",
                profile_name=custom_prof.name,
                subtype_id=None,
                subtype_name=None,
                sector=custom_prof.sector,
                fit_reason="Configuración abierta para personalizar libremente los 15 indicadores del catálogo.",
                suggested_answers=c_ans,
                suggested_weights=c_weights,
                suggested_constraints=c_constraints,
            )
        )

    full_title = f"«{profile.name} — {subtype_name}»" if subtype_name else f"«{profile.name}»"
    summary = (
        f"Recomendación principal: {full_title}. {top_reason} "
        f"Revisa la previsualización o alterna entre sugerencias antes de cargar en el configurador."
    )

    resolved_base = resolve_profile(profile, registry.metrics, subtype_id=subtype_id, answers=answers)
    warnings = list(dict.fromkeys(resolved_base.profile.warnings))

    return RequirementProposal(
        engine="deterministic_nlu",
        recommended_profile_id=profile.id,
        recommended_profile_name=profile.name,
        recommended_subtype_id=subtype_id,
        recommended_subtype_name=subtype_name,
        detected_sector=profile.sector,
        confidence=confidence,
        summary=summary,
        detected_needs=needs,
        exclusions_applied=exclusions,
        unmeasurable_notices=unmeasurable_notices,
        suggested_answers=answers,
        suggested_weights=weights,
        suggested_constraints=constraints,
        alternatives=alternatives,
        warnings=warnings,
    )


def _resolve_gemini_credentials() -> tuple[str | None, str]:
    key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL")
    if "PYTEST_CURRENT_TEST" not in os.environ:
        candidates = [PROJECT_DIR / ".env"]
        git_Marker = PROJECT_DIR / ".git"
        if git_Marker.is_file():
            try:
                raw_gitdir = git_Marker.read_text(encoding="utf-8").strip()
                if raw_gitdir.startswith("gitdir:"):
                    git_path = Path(raw_gitdir.split(":", 1)[1].strip())
                    main_repo = git_path.parents[2]
                    if (main_repo / ".env").is_file():
                        candidates.append(main_repo / ".env")
            except OSError:
                pass
        existing = [p for p in candidates if p.is_file()]
        if existing:
            newest = max(existing, key=lambda p: p.stat().st_mtime)
            local = dotenv_values(newest)
            if local.get("GEMINI_API_KEY"):
                key = local.get("GEMINI_API_KEY")
            if local.get("GEMINI_MODEL"):
                model = local.get("GEMINI_MODEL")
    clean_key = key.strip() if key else ""
    clean_model = (model or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return (clean_key or None), clean_model


def _catalog_prompt_context(registry: Registry) -> str:
    metrics_summary = [
        {
            "id": m.id,
            "label": m.label,
            "unit": m.unit,
            "direction": m.direction,
            "scope": m.scope,
            "min": m.valid_min,
            "max": m.valid_max,
        }
        for m in registry.metrics.values()
    ]
    catalog_summary: list[dict[str, Any]] = []
    for prof in registry.profiles.values():
        questions = [
            {
                "id": q.id,
                "prompt": q.prompt,
                "type": q.question_type,
                "unit": q.unit,
                "min": q.min_value,
                "max": q.max_value,
                "options": (
                    [{"id": opt.id, "label": opt.label} for opt in q.options]
                    if q.question_type == "select"
                    else None
                ),
                "applies_to_subtypes": q.applies_to_subtypes,
            }
            for q in prof.questionnaire
        ]
        allowed_constraints = [
            {
                "metric_id": c.metric_id,
                "operators": list(c.operators),
                "unit": registry.metrics[c.metric_id].unit,
            }
            for c in prof.allowed_constraints
            if c.metric_id in registry.metrics
        ]
        catalog_summary.append(
            {
                "profile_id": prof.id,
                "name": prof.name,
                "sector": prof.sector,
                "description": prof.description,
                "subtypes": [
                    {"id": s.id, "name": s.name, "description": s.description}
                    for s in prof.subtypes
                ],
                "questions": questions,
                "allowed_constraints": allowed_constraints,
                "criteria_metrics": [c.metric_id for c in prof.criteria],
            }
        )
    return json.dumps(
        {"metrics": metrics_summary, "profiles": catalog_summary},
        ensure_ascii=False,
    )


def _try_gemini_parse(
    description: str,
    registry: Registry,
    fallback: RequirementProposal,
    *,
    api_key: str,
    model: str,
    http_client: httpx.Client | None = None,
) -> RequirementProposal | None:
    system_instruction = (
        "Eres el arquitecto experto de localización territorial de SiteOptima. "
        "Analiza la descripción en lenguaje natural del usuario y devuelve EXCLUSIVAMENTE un objeto JSON válido con las claves:\n"
        "- profile_id: string con el ID exacto de un perfil del catálogo ('data_center', 'factory', 'logistics_hub', 'rd_center', 'theme_park' o 'custom'). IMPORTANTE: elige 'custom' si el usuario exige ponderar indicadores que NO existen en criteria_metrics del perfil sectorial (por ejemplo, pedir población total / gente de la zona o turismo para un centro de datos) o si pide una combinación totalmente a medida.\n"
        "- subtype_id: string con el ID exacto de un subtipo válido de ese perfil, o null si profile_id == 'custom'. Nota: cada subtipo tiene su propia lista de criteria_metrics.\n"
        "- confidence: string exacto entre 'high', 'medium' o 'low'.\n"
        "- summary: string breve en español (1-2 frases) justificando técnicamente por qué encaja ese perfil/subtipo y los pesos aplicados.\n"
        "- answers: objeto {pregunta_id: valor} respondiendo las preguntas aplicables del cuestionario según lo descrito, convirtiendo unidades si hace falta (ej. GW/kW -> MW, m²/km² -> ha, l/s o m³/h -> m³/día). Si el usuario pide explícitamente ignorar una dimensión (ej. 'ignora la red eléctrica'), NO rellenes la pregunta de potencia eléctrica para no imponer restricciones no deseadas.\n"
        "- constraints: array opcional de objetos {\"metric_id\": str, \"operator\": \"lte\"|\"gte\", \"value\": number} para umbrales explícitos mencionados por el usuario usando solo allowed_constraints del perfil/subtipo, omitiendo dimensiones que el usuario haya mandado ignorar.\n"
        "- negated_metrics: array de metric_id (tanto de criterios como de restricciones) que el usuario excluye, ignora o niega explícitamente (ej. 'ignora la red eléctrica' -> ['substation_distance_km', 'grid_demand_capacity_mw'], 'sin agua' -> ['water_stress_index', 'water_demand_m3_day'], 'sin aeropuerto' -> ['airport_distance_km'], 'sin placas solares' -> ['solar_pv_potential_kwh_kwp']; ojo: 'sin inundaciones' NO niega la métrica sino que exige baja inundabilidad).\n"
        "- weight_overrides: objeto opcional {metric_id: peso_0_a_100} aplicable a CUALQUIER perfil cuando el usuario expresa prioridades explícitas o exclusivas (ej. 'lo único relevante es X e Y' -> pon 0 en el resto de criterios del perfil y reparte 100 entre X e Y; 'prioriza mucho X' -> sube X). Usa solo metric_id válidos del perfil/subtipo elegido.\n"
        "- custom_weights: alias opcional de weight_overrides cuando profile_id == 'custom'.\n"
        "- detected_needs: array de strings breves en español resumiendo requisitos e interpretaciones detectadas.\n"
        "- exclusions_applied: array de strings explicando las negaciones o exclusiones respetadas.\n"
        "- unmeasurable_notices: array de strings advirtiendo de factores pedidos por el usuario que NO existen en las métricas regionales (ej. ferrocarril/puerto seco, puerto marítimo, precio de suelo €/m², costes salariales, actitud social/aceptación vecinal cualitativa, impuestos/subvenciones, gasoductos o latencia óptica en ms).\n"
        "Respeta estrictamente las negaciones, los focos exclusivos ('lo único relevante...') y NUNCA inventes IDs fuera del catálogo.\n"
        f"CATÁLOGO: {_catalog_prompt_context(registry)}"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": description}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    url = GEMINI_ENDPOINT.format(model=model)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    try:
        if http_client is not None:
            response = http_client.post(url, headers=headers, json=payload)
        else:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        body = response.json()
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
    except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Fallback a NLU determinista (Gemini no disponible: %s)", type(exc).__name__)
        return None

    rec_pid = parsed.get("profile_id")
    if not isinstance(rec_pid, str) or rec_pid not in registry.profiles:
        return None
    profile = registry.profiles[rec_pid]

    rec_sid = parsed.get("subtype_id")
    valid_sids = {s.id for s in profile.subtypes}
    if rec_sid is not None and (not isinstance(rec_sid, str) or rec_sid not in valid_sids):
        rec_sid = profile.default_subtype_id
    if rec_sid is None and profile.default_subtype_id is not None and rec_pid != "custom":
        rec_sid = profile.default_subtype_id

    # Validar cada respuesta sugerida por Gemini contra las reglas estrictas del cuestionario
    clean_answers: dict[str, str | float] = {}
    raw_answers = parsed.get("answers")
    if isinstance(raw_answers, dict):
        q_map = {q.id: q for q in profile.questionnaire}
        for q_id, val in raw_answers.items():
            q = q_map.get(q_id)
            if q is None:
                continue
            if q.question_type == "select" and isinstance(val, str) and any(o.id == val for o in q.options):
                clean_answers[q_id] = val
            elif q.question_type == "number" and not isinstance(val, bool) and isinstance(val, (int, float)) and isfinite(val) and val > 0:
                target_metric = registry.metrics.get(q.target_constraint_metric or "")
                min_b = q.min_value if q.min_value is not None else (target_metric.valid_min if target_metric else 0.0)
                max_b = q.max_value if q.max_value is not None else (target_metric.valid_max if target_metric else float(val))
                clean_answers[q_id] = min(max_b, max(min_b, float(val)))

    try:
        resolved = resolve_profile(profile, registry.metrics, subtype_id=rec_sid, answers=clean_answers)
    except ValueError:
        return None

    weights = {k: round(v, 1) for k, v in resolved.weights.items()}

    # Aplicar ajustes explícitos de pesos propuestos por Gemini (en cualquier perfil) respetando los criterios del catálogo
    raw_weight_overrides = parsed.get("weight_overrides")
    raw_custom_weights = parsed.get("custom_weights")
    merged_overrides: dict[str, Any] = {}
    if isinstance(raw_custom_weights, dict):
        merged_overrides.update(raw_custom_weights)
    if isinstance(raw_weight_overrides, dict):
        merged_overrides.update(raw_weight_overrides)
    if merged_overrides:
        candidate_weights = dict(weights)
        for m_id, w_val in merged_overrides.items():
            if m_id in candidate_weights and not isinstance(w_val, bool) and isinstance(w_val, (int, float)) and isfinite(w_val):
                candidate_weights[m_id] = round(min(100.0, max(0.0, float(w_val))), 1)
        if any(v > 0 for v in candidate_weights.values()):
            weights = candidate_weights

    # Preparar conjunto de métricas excluidas/negadas (tanto por Gemini como por el analizador léxico)
    negated_set: set[str] = set()
    raw_negated = parsed.get("negated_metrics")
    if isinstance(raw_negated, list):
        negated_set.update(str(m) for m in raw_negated if isinstance(m, str) and m in registry.metrics)
    if any("Red eléctrica excluida" in ex for ex in fallback.exclusions_applied):
        negated_set.update({"substation_distance_km", "grid_demand_capacity_mw"})
    if any("Sin consumo relevante de agua" in ex for ex in fallback.exclusions_applied):
        negated_set.update({"water_stress_index", "water_demand_m3_day"})
    if any("Sin dependencia aeroportuaria" in ex for ex in fallback.exclusions_applied):
        negated_set.add("airport_distance_km")
    if any("Sin generación solar" in ex for ex in fallback.exclusions_applied):
        negated_set.add("solar_pv_potential_kwh_kwp")

    if "grid_demand_capacity_mw" in negated_set or "substation_distance_km" in negated_set:
        clean_answers.pop("power_capacity_mw", None)
        clean_answers.pop("power_demand_mw", None)
        clean_answers.pop("fleet_and_automation_mw", None)
        clean_answers.pop("lab_power_mw", None)

    # Combinar restricciones del cuestionario resuelto + umbrales propuestos por Gemini + umbrales cuantitativos locales
    allowed_ids = {c.metric_id: c for c in resolved.profile.allowed_constraints}
    constraints_map: dict[tuple[str, str], ConstraintInput] = {
        (c.metric_id, c.operator): c for c in resolved.derived_constraints
    }
    raw_constraints = parsed.get("constraints")
    if isinstance(raw_constraints, list):
        for item in raw_constraints:
            if not isinstance(item, dict):
                continue
            m_id = item.get("metric_id")
            op = item.get("operator")
            val = item.get("value")
            if (
                isinstance(m_id, str)
                and m_id in allowed_ids
                and isinstance(op, str)
                and op in allowed_ids[m_id].operators
                and not isinstance(val, bool)
                and isinstance(val, (int, float))
                and isfinite(val)
            ):
                metric = registry.metrics[m_id]
                bounded = min(metric.valid_max, max(metric.valid_min, float(val)))
                constraints_map.setdefault(
                    (m_id, op),
                    ConstraintInput(metric_id=m_id, operator=op, value=bounded, unit=metric.unit),
                )

    for local_c in fallback.suggested_constraints:
        cdef = allowed_ids.get(local_c.metric_id)
        if cdef and local_c.operator in cdef.operators:
            constraints_map.setdefault((local_c.metric_id, local_c.operator), local_c)

    # Respetar exclusiones/negaciones explícitas sobre pesos y restricciones sin dejar todos los pesos a 0
    for m_id in negated_set:
        if m_id in weights and any(v > 0 for k, v in weights.items() if k != m_id):
            weights[m_id] = 0.0
        for op in ("lte", "gte"):
            constraints_map.pop((m_id, op), None)
        if m_id == "water_stress_index":
            constraints_map.pop(("water_demand_m3_day", "gte"), None)
        if m_id == "substation_distance_km":
            constraints_map.pop(("grid_demand_capacity_mw", "gte"), None)
        if (
            m_id == "grid_demand_capacity_mw"
            and "substation_distance_km" in negated_set
            and "substation_distance_km" in weights
            and any(v > 0 for k, v in weights.items() if k != "substation_distance_km")
        ):
            weights["substation_distance_km"] = 0.0

    subtype_obj = next((s for s in profile.subtypes if s.id == rec_sid), None)
    conf = parsed.get("confidence")
    if conf in {"high", "medium", "low"}:
        confidence: Any = conf
    elif not isinstance(conf, bool) and isinstance(conf, (int, float)) and isfinite(conf):
        confidence = "high" if conf >= 0.75 else ("medium" if conf >= 0.45 else "low")
    else:
        confidence = fallback.confidence

    needs = [str(x) for x in parsed.get("detected_needs", []) if isinstance(x, str) and x.strip()] or fallback.detected_needs
    exclusions = list(
        dict.fromkeys(
            [
                *[str(x) for x in parsed.get("exclusions_applied", []) if isinstance(x, str) and x.strip()],
                *fallback.exclusions_applied,
            ]
        )
    )
    notices = list(
        dict.fromkeys(
            [
                *[str(x) for x in parsed.get("unmeasurable_notices", []) if isinstance(x, str) and x.strip()],
                *fallback.unmeasurable_notices,
            ]
        )
    )
    summary_str = parsed.get("summary")
    summary = summary_str.strip() if isinstance(summary_str, str) and len(summary_str.strip()) >= 10 else fallback.summary

    # Filtrar alternativas para no repetir la elección principal de Gemini
    alts = [
        alt for alt in fallback.alternatives if (alt.profile_id, alt.subtype_id) != (profile.id, rec_sid)
    ]
    if (fallback.recommended_profile_id, fallback.recommended_subtype_id) != (profile.id, rec_sid):
        alts.insert(
            0,
            AlternativePreset(
                profile_id=fallback.recommended_profile_id,
                profile_name=fallback.recommended_profile_name,
                subtype_id=fallback.recommended_subtype_id,
                subtype_name=fallback.recommended_subtype_name,
                sector=fallback.detected_sector,
                fit_reason="Alternativa detectada por análisis léxico directo.",
                suggested_answers=fallback.suggested_answers,
                suggested_weights=fallback.suggested_weights,
                suggested_constraints=fallback.suggested_constraints,
            ),
        )

    return RequirementProposal(
        engine="gemini_hybrid",
        recommended_profile_id=profile.id,
        recommended_profile_name=profile.name,
        recommended_subtype_id=rec_sid,
        recommended_subtype_name=subtype_obj.name if subtype_obj else None,
        detected_sector=profile.sector,
        confidence=confidence,
        summary=summary,
        detected_needs=needs[:8],
        exclusions_applied=exclusions[:5],
        unmeasurable_notices=notices[:6],
        suggested_answers=clean_answers,
        suggested_weights=weights,
        suggested_constraints=list(constraints_map.values()),
        alternatives=alts[:2],
        warnings=list(dict.fromkeys(resolved.profile.warnings)),
    )


def parse_requirements(
    description: str,
    registry: Registry,
    *,
    api_key: str | None = None,
    model: str | None = None,
    http_client: httpx.Client | None = None,
) -> RequirementProposal:
    deterministic = _deterministic_parse(description, registry)
    resolved_key = api_key if api_key is not None else _resolve_gemini_credentials()[0]
    resolved_model = model or _resolve_gemini_credentials()[1]
    if not resolved_key:
        return deterministic

    hybrid = _try_gemini_parse(
        description,
        registry,
        deterministic,
        api_key=resolved_key,
        model=resolved_model,
        http_client=http_client,
    )
    return hybrid if hybrid is not None else deterministic

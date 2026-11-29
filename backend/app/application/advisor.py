"""Motor híbrido de interpretación de proyectos en lenguaje natural.

1. Motor NLU determinista avanzado (por defecto y respaldo garantizado):
   - Segmentación en cláusulas afirmativas y negativas (respeta exclusiones como «sin agua» o «sin aeropuerto»).
   - Interpretación de potencia eléctrica y distancias para orientar la selección del perfil.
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
from collections.abc import Collection
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from app.application.contracts import AlternativePreset, RequirementProposal
from app.domain.models import ConstraintDefinition, ConstraintInput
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
            "hotel",
            "cadena hotelera",
            "eco-hotel",
            "complejo hotelero",
            "hotel vacacional",
            "hotel de lujo",
            "eco-resort",
            "complejo turistico",
            "balneario",
            "destino vacacional",
        ),
        2.3,
        "Complejo hotelero o resort vacacional orientado a destinos consolidados con acceso aeroportuario.",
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
        "El criterio ferroviario mide distancia a la vía principal. El acceso de mercancías y a terminales intermodales requiere verificación.",
    ),
    (
        ("puerto maritimo", "puerto comercial", "transporte maritimo", "barco", "contenedores maritimos", "muelle portuario"),
        "El criterio portuario mide proximidad a puertos y terminales de ferris. La capacidad comercial y el acceso viario requieren verificación.",
    ),
    (
        ("precio del suelo", "suelo barato", "terreno economico", "coste del terreno", "eur/m2", "€/m2", "alquiler barato"),
        "Precio de suelo o alquiler industrial (€/m²): no existen series abiertas homogéneas a escala NUTS; consultar oferta inmologística y catálogos de suelo público locales.",
    ),
    (
        ("salarios bajos", "coste laboral", "mano de obra barata", "sueldos competitivos"),
        "Los costes salariales sectoriales y los convenios requieren información específica.",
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
    (
        ("hectarea", " ha ", " m2", "metros cuadrados"),
        "Superficie continua de parcela: el indicador regional mide proporción de suelo llano; la disponibilidad de fincas continuas con esa superficie requiere verificación urbanística local.",
    ),
)

_SUSTAINABILITY_DISABLE_TERMS: tuple[str, ...] = (
    "sostenibilidad",
    "criterios sostenibles",
    "criterios ambientales",
    "factor ambiental",
    "factores ambientales",
    "medio ambiente",
    "medioambiental",
    "energias renovables",
    "energia renovable",
    "criterios verdes",
    "transicion verde",
    "esg",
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
    "desactiva ",
    "desactivar ",
    "desactivando ",
    "cero consumo ",
    "nulo consumo ",
    "bajo consumo de ",
    "independiente de ",
    "da igual ",
    "no importa ",
    "no me importa ",
    "no interesa ",
    "no me interesa ",
    "no nos interesa ",
    "irrelevante ",
)

_METRIC_FOCUS_SIGNALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("flat_land_share_pct", ("llan", "terreno plano", "pendiente suave", "topografia suave")),
    ("substation_distance_km", ("subestacion", "red electrica", "alta tension", "media tension", "acometida electrica")),
    ("nearby_grid_demand_capacity_mw", ("capacidad electrica", "capacidad del nodo")),
    ("higher_education_15_plus_pct", ("educacion superior", "titulados")),
    ("road_access_distance_km", ("autovia", "autopista", "carretera", "red viaria", "acceso viario")),
    ("airport_distance_km", ("aeropuerto", "vuelos", "conexion aerea", "terminal aerea", "carga aerea", "avion")),
    ("flood_exposure_pct", ("inundacion", "inundable", "riesgo fluvial")),
    ("mean_temperature_c", ("temperatura", "clima fresco", "clima frio", "free cooling")),
    ("rail_line_distance_km", ("ferrocarril", "via ferrea", "ferroviari")),
    ("port_distance_km", ("puerto maritimo", "puerto comercial", "cercania al puerto", "distancia a puertos")),
    ("wind_capacity_factor_pct", ("eolic", "factor de capacidad del viento")),
    ("built_up_land_share_pct", ("cobertura artificial", "suelo transformado")),
    ("flood_exposure_500y_pct", ("inundacion t500", "inundacion de 500")),
    ("tourist_dwellings_typical_count", ("viviendas turisticas", "licencias turisticas")),
    ("domestic_water_use_per_capita", ("consumo domestico de agua",)),
    ("annual_water_use_m3", ("consumo anual de agua",)),
    ("surface_water_distance_km", ("cercania a rios", "proximidad a embalses", "distancia al rio")),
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
            r"\b(?=(?:sin\s+(?:consumo|uso|necesidad|dependencia|requerir|placas|aeropuerto|agua|subestacion|red|sostenibilidad|criterios|energias?|medio\s+ambiente))|(?:no\s+(?:me\s+|nos\s+)?(?:necesit\w*|requier\w*|precis\w*|us\w*|consum\w*|depend\w*|import\w*|interes\w*|convien\w*))|(?:ignor\w*\s+)|(?:descart\w*\s+)|(?:omit\w*\s+)|(?:prescind\w*\s+)|(?:desactiv\w*\s+))",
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


def _excluded_metrics(text: str) -> set[str]:
    excluded = {key for key, terms in _METRIC_FOCUS_SIGNALS if any(term in text for term in terms)}
    if "substation_distance_km" in excluded or "nearby_grid_demand_capacity_mw" in excluded:
        excluded.update({"substation_distance_km", "nearby_grid_demand_capacity_mw"})
    return excluded


def _focused_metrics(affirmative: str, negated: str, available: Collection[str]) -> list[str]:
    markers = [affirmative.find(marker) for marker in _EXCLUSIVE_FOCUS_MARKERS if marker in affirmative]
    focus = affirmative[min(markers):] if markers else affirmative
    excluded = _excluded_metrics(negated)
    return [
        key for key, terms in _METRIC_FOCUS_SIGNALS
        if key in available and key not in excluded and any(term in focus for term in terms)
    ]


def _apply_exclusions(
    weights: dict[str, float],
    constraints: dict[tuple[str, str], ConstraintInput],
    excluded: set[str],
) -> None:
    if any(value > 0 for key, value in weights.items() if key not in excluded):
        for key in excluded & weights.keys():
            weights[key] = 0.0
    for key in list(constraints):
        if key[0] in excluded:
            del constraints[key]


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


def _negates_sustainability(negated_text: str, full_norm: str) -> bool:
    if any(term in negated_text for term in _SUSTAINABILITY_DISABLE_TERMS):
        return True
    return bool(
        re.search(
            r"\b(?:desactiv\w*|apag\w*|quit\w*)\s+(?:la\s+|los\s+)?(?:sostenibilidad|criterios\s+ambientales|energias?\s+renovables?)\b",
            full_norm,
        )
    )


def _build_configuration_for_target(
    profile_id: str,
    subtype_id: str | None,
    affirmative_text: str,
    negated_text: str,
    registry: Registry,
    *,
    full_norm: str = "",
) -> tuple[bool, dict[str, str | float], dict[str, float], list[ConstraintInput], list[str], list[str]]:
    profile = registry.profiles[profile_id]
    answers: dict[str, str | float] = {}
    needs: list[str] = []
    exclusions: list[str] = []

    sustainability_enabled = not _negates_sustainability(negated_text, full_norm or f"{affirmative_text} {negated_text}")
    negates_airport = any(k in negated_text for k in ("aeropuerto", "vuelos", "carga aerea", "avion"))
    negates_solar = any(k in negated_text for k in ("solar", "fotovoltaic", "autoconsumo", "placas"))
    negates_water = "agua" in negated_text
    negated_metrics = _excluded_metrics(negated_text)
    if negates_water:
        negated_metrics.update({"domestic_water_use_per_capita", "annual_water_use_m3", "surface_water_distance_km"})
        exclusions.append("Sin consumo relevante de agua: se excluyen penalizaciones hídricas adicionales.")
    if not sustainability_enabled:
        exclusions.append("Criterios transversales de sostenibilidad y renovables desactivados (100 % peso operativo).")
    if negates_airport:
        exclusions.append("Sin dependencia aeroportuaria: se excluyen los criterios y umbrales de aeropuertos.")
    if "substation_distance_km" in negated_metrics:
        exclusions.append("Red eléctrica excluida.")
    if "road_access_distance_km" in negated_metrics:
        exclusions.append("Red viaria excluida.")

    mw_val, mw_note = (
        (None, None)
        if "substation_distance_km" in negated_metrics
        else _extract_power_mw(affirmative_text)
    )
    road_km, road_note = _extract_distance_limit(affirmative_text, r"autovia|autopista|carretera|via principal", 1.0)
    air_km, air_note = (
        (None, None)
        if negates_airport
        else _extract_distance_limit(affirmative_text, r"aeropuerto|terminal aerea", 1.1)
    )

    has_renewables = sustainability_enabled and not negates_solar and any(
        k in affirmative_text
        for k in (
            "solar",
            "fotovoltaic",
            "autoconsumo",
            "ppa local",
            "ppa fisico",
            "ppa renovable",
            "cubierta solar",
            "energia renovable",
            "energias renovables",
            "100% renovable",
            "100 % renovable",
            "net zero",
            "descarboniz",
            "eolica",
        )
    )
    has_rail = sustainability_enabled and "rail_line_distance_km" not in negated_metrics and any(
        k in affirmative_text for k in ("ferrocarril", "ferroviari", "intermodal", "tren de mercancias", "autopista ferroviaria")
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
            answers["power_capacity_mw"] = min(1000.0, max(1.0, mw_val))
            if mw_note:
                needs.append(mw_note)
        if negates_water:
            answers["cooling_technology"] = "closed_loop_dry"
        elif any(k in affirmative_text for k in ("torres evaporativas", "evaporativ", "adiabatic")):
            answers["cooling_technology"] = "evaporative_towers"
            needs.append("Refrigeración evaporativa/adiabática con mayor sensibilidad a presión hídrica.")
        if has_renewables:
            answers["energy_sourcing"] = "onsite_solar_ppa"
            needs.append("Suministro renovable local / PPA físico refuerza recurso renovable y suelo llano.")
    elif profile_id == "factory":
        if mw_val is not None:
            answers["power_demand_mw"] = min(500.0, max(1.0, mw_val))
            if mw_note:
                needs.append(mw_note)
        if has_jit:
            answers["logistics_urgency"] = "just_in_time_corridor"
            needs.append("Cadena logística Just-in-Time con prioridad a las vías principales.")
        elif has_air:
            answers["logistics_urgency"] = "international_air_freight"
            needs.append("Conexión aeroportuaria para componentes críticos o equipos globales.")
        elif has_rail:
            answers["logistics_urgency"] = "intermodal_rail_corridor"
            needs.append("Priorización de corredor intermodal ferroviario de bajas emisiones.")
        if has_renewables:
            answers["industrial_decarbonization"] = "electrified_renewable_process"
            needs.append("Proceso electrificado con refuerzo de generación renovable regional.")
    elif profile_id == "logistics_hub":
        if mw_val is not None:
            answers["fleet_and_automation_mw"] = min(200.0, max(1.0, mw_val))
            if mw_note:
                needs.append(mw_note)
        if has_air:
            answers["air_cargo_integration"] = "express_air_hub"
            needs.append("Operativa vinculada a carga aérea o paquetería exprés.")
        if has_rail:
            answers["intermodal_strategy"] = "rail_first_corridor"
            needs.append("Estrategia intermodal con refuerzo del acceso ferroviario.")
    elif profile_id == "rd_center":
        if (mw_val is not None and mw_val >= 5) or any(
            k in affirmative_text for k in ("cluster gpu", "planta piloto", "bancos de ensayo", "sala limpia", "sala blanca")
        ):
            answers["compute_or_pilot_load"] = "high_power_pilot"
            needs.append("Infraestructura experimental de media tensión y suministro renovable reforzado.")
        if any(k in affirmative_text for k in ("campus propio", "campus independiente", "nueva construccion")):
            answers["campus_format"] = "greenfield_campus"
        if air_km is not None and air_km <= 60:
            answers["international_connectivity"] = "strict_airport_60km"
    elif profile_id == "theme_park":
        if has_air:
            answers["visitor_origin_focus"] = "international_fly_in"
            answers["max_airport_transfer"] = "under_60_km"
            needs.append("Público vacacional con llegada aérea.")
        elif any(k in affirmative_text for k in ("familiar", "escolar", "pase anual", "residentes", "excursion de dia")):
            answers["visitor_origin_focus"] = "resident_day_trip"
            needs.append("Público de proximidad con prioridad al acceso viario y ferroviario.")
        if not negates_water and any(k in affirmative_text for k in ("piscinas de olas", "laguna", "spa", "parque acuatico")):
            answers["water_and_landscape_footprint"] = "high_water_amenity"

    resolved = resolve_profile(
        profile,
        registry.metrics,
        subtype_id=subtype_id,
        answers=answers,
        sustainability_enabled=sustainability_enabled,
    )
    weights = dict(resolved.weights)
    constraints_by_key: dict[tuple[str, str], ConstraintInput] = {
        (c.metric_id, c.operator): c for c in resolved.derived_constraints
    }
    allowed_map = {c.metric_id: c for c in resolved.profile.allowed_constraints}

    focused_metrics = _focused_metrics(affirmative_text, negated_text, weights)
    has_exclusive_focus = any(marker in affirmative_text for marker in _EXCLUSIVE_FOCUS_MARKERS)
    if focused_metrics and (has_exclusive_focus or profile_id == "custom"):
        share = round(100.0 / len(focused_metrics), 1)
        weights = {key: share if key in focused_metrics else 0.0 for key in weights}
        if has_exclusive_focus:
            labels = ", ".join(registry.metrics[key].label for key in focused_metrics)
            needs.append(f"Prioridad exclusiva aplicada sobre {labels}.")
    elif sustainability_enabled:
        needs.append("Cuota transversal de sostenibilidad y energías renovables activa (17,5 % base).")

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
    if strict_flood:
        _try_add_constraint("flood_exposure_pct", "lte", 5.0, "Exigencia estricta frente a inundabilidad (≤ 5 %)")

    _apply_exclusions(weights, constraints_by_key, negated_metrics)
    return (
        sustainability_enabled,
        answers,
        {k: round(v, 1) for k, v in weights.items()},
        list(constraints_by_key.values()),
        list(dict.fromkeys(needs)),
        exclusions,
    )


def _deterministic_parse(description: str, registry: Registry) -> RequirementProposal:
    norm = _normalize(description)
    affirmative_clauses, negated_clauses = _split_clauses(norm)
    affirmative_text = " . ".join(affirmative_clauses)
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
    if "substation_distance_km" in _excluded_metrics(negated_text):
        mw_val = None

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
    all_requested_metrics = _focused_metrics(affirmative_text, negated_text, registry.metrics)
    if has_exclusive_focus and all_requested_metrics and profile_id != "custom" and "custom" in registry.profiles:
        cand_profile = registry.profiles[profile_id]
        cand_sub = next((s for s in cand_profile.subtypes if s.id == subtype_id), None)
        cand_criteria = {c.metric_id for c in (cand_sub.criteria if cand_sub else cand_profile.criteria)}
        missing_in_preset = [m for m in all_requested_metrics if m not in cand_criteria]
        if missing_in_preset:
            original = ((profile_id, subtype_id), (3.0, top_reason))
            ranked_targets = [(("custom", None), (3.0, top_reason)), original, *ranked_targets[1:]]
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

    sustainability_enabled, answers, weights, constraints, needs, exclusions = _build_configuration_for_target(
        profile_id, subtype_id, affirmative_text, negated_text, registry, full_norm=norm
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
        alt_sust, alt_ans, alt_weights, alt_constraints, _, _ = _build_configuration_for_target(
            alt_pid, alt_sid, affirmative_text, negated_text, registry, full_norm=norm
        )
        alternatives.append(
            AlternativePreset(
                profile_id=alt_pid,
                profile_name=alt_profile.name,
                subtype_id=alt_sid,
                subtype_name=alt_sub_obj.name if alt_sub_obj else None,
                sector=alt_profile.sector,
                fit_reason=alt_reason,
                suggested_sustainability_enabled=alt_sust,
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
        c_sust, c_ans, c_weights, c_constraints, _, _ = _build_configuration_for_target(
            "custom", None, affirmative_text, negated_text, registry, full_norm=norm
        )
        alternatives.append(
            AlternativePreset(
                profile_id="custom",
                profile_name=custom_prof.name,
                subtype_id=None,
                subtype_name=None,
                sector=custom_prof.sector,
                fit_reason="Configuración abierta para personalizar libremente los 17 indicadores del catálogo.",
                suggested_sustainability_enabled=c_sust,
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

    resolved_base = resolve_profile(
        profile,
        registry.metrics,
        subtype_id=subtype_id,
        answers=answers,
        sustainability_enabled=sustainability_enabled,
    )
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
        suggested_sustainability_enabled=sustainability_enabled,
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
    if (key is None or model is None) and "PYTEST_CURRENT_TEST" not in os.environ:
        env_files = [PROJECT_DIR / ".env"]
        marker = PROJECT_DIR / ".git"
        if marker.is_file():
            try:
                prefix, separator, directory = marker.read_text(encoding="utf-8").strip().partition(":")
                if prefix == "gitdir" and separator and directory.strip():
                    git_dir = (PROJECT_DIR / directory.strip()).resolve()
                    common_dir = (git_dir / "commondir").read_text(encoding="utf-8").strip()
                    if common_dir:
                        common = (git_dir / common_dir).resolve()
                        if common.name == ".git":
                            env_files.append(common.parent / ".env")
            except OSError:
                pass
        for env_file in env_files:
            if key is not None and model is not None:
                break
            if env_file.is_file():
                local = dotenv_values(env_file)
                if key is None:
                    key = local.get("GEMINI_API_KEY")
                if model is None:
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
    def constraint_summary(constraints: list[ConstraintDefinition]) -> list[dict[str, Any]]:
        return [
            {"metric_id": rule.metric_id, "operators": rule.operators, "unit": registry.metrics[rule.metric_id].unit}
            for rule in constraints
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
        catalog_summary.append(
            {
                "profile_id": prof.id,
                "name": prof.name,
                "sector": prof.sector,
                "description": prof.description,
                "default_subtype_id": prof.default_subtype_id,
                "subtypes": [
                    {
                        "id": subtype.id, "name": subtype.name, "description": subtype.description,
                        "criteria_metrics": [criterion.metric_id for criterion in subtype.criteria],
                        "allowed_constraints": constraint_summary(subtype.allowed_constraints),
                    }
                    for subtype in prof.subtypes
                ],
                "questions": questions,
                "allowed_constraints": constraint_summary(prof.allowed_constraints),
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
        "- profile_id: string con el ID exacto de un perfil del catálogo ('data_center', 'factory', 'logistics_hub', 'rd_center', 'theme_park' o 'custom'). IMPORTANTE: elige 'custom' si el usuario exige ponderar indicadores que NO existen en criteria_metrics del perfil sectorial y están disponibles en Modo libre o si pide una combinación totalmente a medida.\n"
        "- subtype_id: string con el ID exacto de un subtipo válido de ese perfil, o null si profile_id == 'custom'. Nota: cada subtipo tiene su propia lista de criteria_metrics.\n"
        "- sustainability_enabled: boolean (true por defecto, manteniendo la cuota transversal del 17,5 % de sostenibilidad y renovables; pon false SOLO si el usuario pide expresamente ignorar o desactivar la sostenibilidad, el medio ambiente o las energías renovables).\n"
        "- confidence: string exacto entre 'high', 'medium' o 'low'.\n"
        "- summary: string breve en español que justifique el perfil, subtipo y pesos.\n"
        "- answers: objeto {pregunta_id: valor} con respuestas válidas del cuestionario aplicable.\n"
        "- constraints: array de objetos {\"metric_id\": str, \"operator\": \"lte\"|\"gte\", \"value\": number}. "
        "Usa solo allowed_constraints del perfil o subtipo y respeta las exclusiones.\n"
        "- negated_metrics: array de identificadores del catálogo que el usuario pide ignorar. "
        "'Sin inundaciones' expresa preferencia por baja exposición.\n"
        "- weight_overrides: objeto {metric_id: peso_0_a_100} para cualquier perfil. Con prioridad exclusiva, "
        "distribuye 100 puntos entre los criterios solicitados y asigna 0 al resto.\n"
        "- custom_weights: alias de weight_overrides para Modo libre.\n"
        "- detected_needs: array de strings breves en español resumiendo requisitos e interpretaciones detectadas.\n"
        "- exclusions_applied: array de strings explicando las negaciones o exclusiones respetadas.\n"
        "- unmeasurable_notices: array de strings advirtiendo de factores pedidos por el usuario que NO existen en las métricas regionales (ej. precio de suelo €/m², costes salariales, actitud social/aceptación vecinal cualitativa, impuestos/subvenciones, gasoductos o latencia óptica en ms).\n"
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

    if not isinstance(parsed, dict):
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

    affirmative, negated = _split_clauses(_normalize(description))
    affirmative_text = " . ".join(affirmative)
    negated_text = " . ".join(negated)
    negated_set = _excluded_metrics(negated_text)
    if "agua" in negated_text:
        negated_set.update({"domestic_water_use_per_capita", "annual_water_use_m3", "surface_water_distance_km"})
    raw_negated = parsed.get("negated_metrics")
    if isinstance(raw_negated, list):
        negated_set.update(metric for metric in raw_negated if isinstance(metric, str) and metric in registry.metrics)
    if negated_set & {"substation_distance_km", "nearby_grid_demand_capacity_mw"}:
        negated_set.update({"substation_distance_km", "nearby_grid_demand_capacity_mw"})

    raw_sust = parsed.get("sustainability_enabled")
    sustainability_enabled = (
        (raw_sust if isinstance(raw_sust, bool) else True)
        and fallback.suggested_sustainability_enabled
    )

    focused = []
    if any(marker in affirmative_text for marker in _EXCLUSIVE_FOCUS_MARKERS):
        focused = [
            metric for metric in _focused_metrics(affirmative_text, negated_text, registry.metrics)
            if metric not in negated_set
        ]
    selected = next((subtype for subtype in profile.subtypes if subtype.id == rec_sid), profile)
    selected_metrics = {criterion.metric_id for criterion in selected.criteria}
    custom = registry.profiles.get("custom")
    if custom and not set(focused) <= selected_metrics:
        custom_metrics = {criterion.metric_id for criterion in custom.criteria}
        if set(focused) <= custom_metrics:
            profile, rec_sid, selected_metrics = custom, None, custom_metrics
    focused = [metric for metric in focused if metric in selected_metrics]
    changed_profile = profile.id != rec_pid

    # Validar cada respuesta sugerida por Gemini contra las reglas estrictas del cuestionario
    clean_answers: dict[str, str | float] = {}
    raw_answers = parsed.get("answers")
    if isinstance(raw_answers, dict):
        q_map = {
            q.id: q for q in profile.questionnaire
            if not q.applies_to_subtypes or rec_sid in q.applies_to_subtypes
        }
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
        resolved = resolve_profile(
            profile,
            registry.metrics,
            subtype_id=rec_sid,
            answers=clean_answers,
            sustainability_enabled=sustainability_enabled,
        )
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

    if focused:
        share = round(100.0 / len(focused), 1)
        weights = {key: share if key in focused else 0.0 for key in weights}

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
                constraints_map[(m_id, op)] = ConstraintInput(
                    metric_id=m_id, operator=op, value=bounded, unit=metric.unit,
                )

    for local_c in fallback.suggested_constraints:
        cdef = allowed_ids.get(local_c.metric_id)
        if cdef and local_c.operator in cdef.operators:
            constraints_map.setdefault((local_c.metric_id, local_c.operator), local_c)

    _apply_exclusions(weights, constraints_map, negated_set)

    subtype_obj = next((s for s in profile.subtypes if s.id == rec_sid), None)
    conf = parsed.get("confidence")
    if isinstance(conf, str) and conf in {"high", "medium", "low"}:
        confidence: Any = conf
    elif not isinstance(conf, bool) and isinstance(conf, (int, float)) and isfinite(conf):
        confidence = "high" if conf >= 0.75 else ("medium" if conf >= 0.45 else "low")
    else:
        confidence = fallback.confidence

    def messages(key: str) -> list[str]:
        value = parsed.get(key)
        return [item for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []

    needs = messages("detected_needs") or fallback.detected_needs
    exclusions = list(dict.fromkeys([*messages("exclusions_applied"), *fallback.exclusions_applied]))
    notices = list(dict.fromkeys([*messages("unmeasurable_notices"), *fallback.unmeasurable_notices]))
    summary_str = parsed.get("summary")
    summary = summary_str.strip() if isinstance(summary_str, str) and len(summary_str.strip()) >= 10 else fallback.summary
    if changed_profile:
        labels = ", ".join(registry.metrics[metric].label for metric in focused)
        summary = f"Modo libre permite evaluar conjuntamente las prioridades solicitadas: {labels}."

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
                suggested_sustainability_enabled=fallback.suggested_sustainability_enabled,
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
        suggested_sustainability_enabled=sustainability_enabled,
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
    configured_key, configured_model = _resolve_gemini_credentials() if api_key is None or model is None else (None, model)
    resolved_key = api_key if api_key is not None else configured_key
    resolved_model = model or configured_model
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

"""Explain scores using the measured regional indicators and their scope."""

from collections.abc import Sequence

from app.domain.models import ConstraintResult, MetricResult


def measured_comment(metric: MetricResult) -> str:
    value = f"{metric.raw_value:.1f}".replace(".", ",")
    if metric.metric_id == "flat_land_share_pct":
        measured = f"Un {value} % de la superficie representada tiene pendiente de hasta el 5 %."
    elif metric.metric_id == "flood_exposure_pct":
        measured = f"El modelo fluvial estima una profundidad positiva en el {value} % de la superficie representada para un retorno de 100 años."
    elif metric.metric_id in {"airport_distance_km", "substation_distance_km"}:
        target = "al aeropuerto comercial más cercano" if metric.metric_id == "airport_distance_km" else "a la subestación registrada más cercana"
        measured = f"La mediana regional ponderada es de {value} km en línea recta {target}."
    else:
        measured = f"{metric.label} registra {value} {metric.unit}."
    if metric.spatial_coverage is not None:
        measured += f" Cobertura estimada por muestreo: {metric.spatial_coverage:.0%} de la superficie."
    return measured


def weighted_impact(metric: MetricResult, favorable: bool) -> float:
    utility = metric.utility or 0
    return metric.weight * (utility if favorable else 1 - utility)


def explain_region(
    metrics: Sequence[MetricResult],
    constraints: Sequence[ConstraintResult],
    coverage: float,
    threshold: float,
) -> list[str]:
    explanations: list[str] = []
    if coverage + 1e-10 < threshold:
        explanations.append(
            f"La cobertura ponderada ({coverage:.1%}) queda por debajo "
            f"del umbral de publicación ({threshold:.1%})."
        )
    elif coverage < 1 - 1e-10:
        explanations.append(
            f"La puntuación se ha ajustado a la baja por la cobertura ponderada del {coverage:.1%}; "
            "los criterios sin datos aportan cero puntos."
        )

    observed = [
        metric for metric in metrics
        if metric.weight > 0 and metric.utility is not None and metric.raw_value is not None
    ]
    for favorable, label in ((True, "Fortaleza"), (False, "Debilidad")):
        candidates = [metric for metric in observed if ((metric.utility or 0) >= 0.5) == favorable]
        if not candidates:
            continue
        metric = max(candidates, key=lambda item, favorable=favorable: weighted_impact(item, favorable))
        if metric.provider == "fixture":
            explanations.append(f"{label} ponderada: {metric.label} (utilidad del {metric.utility:.0%}).")
        else:
            explanations.append(f"{label} para el perfil. {measured_comment(metric)}")
            limitation = {
                "airport_distance_km": "El acceso por carretera y los tiempos de viaje requieren una comprobación aparte.",
                "substation_distance_km": "La capacidad de conexión y el acceso a la red requieren verificación local.",
                "flood_exposure_pct": "La exposición de una parcela requiere consultar la cartografía de riesgo local.",
            }.get(metric.metric_id, metric.proxy)
            if limitation:
                explanations.append(limitation)
    missing = [metric.label for metric in metrics if metric.weight > 0 and metric.utility is None]
    if missing:
        explanations.append("Indicadores sin evidencia suficiente: " + ", ".join(missing) + ".")
    explanations.extend(check.explanation for check in constraints if check.status != "pass")
    return explanations

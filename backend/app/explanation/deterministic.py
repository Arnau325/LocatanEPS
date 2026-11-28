"""Generate explanations from the scored evidence and constraint checks."""

from collections.abc import Sequence

from app.domain.models import ConstraintResult, MetricResult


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
        explanations.append(f"La puntuación es provisional con una cobertura ponderada del {coverage:.1%}.")

    observed = [
        (metric, metric.utility) for metric in metrics if metric.weight > 0 and metric.utility is not None
    ]
    strengths = [(metric, utility) for metric, utility in observed if utility >= 0.5]
    if strengths:
        metric, utility = max(strengths, key=lambda item: item[0].weight * item[1])
        explanations.append(f"Principal fortaleza ponderada: {metric.label} (utilidad del {utility:.0%}).")
        if metric.proxy:
            explanations.append(metric.proxy)
    weaknesses = [(metric, utility) for metric, utility in observed if utility < 0.5]
    if weaknesses:
        metric, utility = max(weaknesses, key=lambda item: item[0].weight * (1 - item[1]))
        explanations.append(f"Principal debilidad ponderada: {metric.label} (utilidad del {utility:.0%}).")
    explanations.extend(check.explanation for check in constraints if check.status != "pass")
    return explanations

from collections import Counter, defaultdict
from datetime import UTC, datetime
from statistics import fmean
from uuid import uuid4

from app.application.contracts import (
    Analysis,
    AnalysisRequest,
    Coverage,
    GeoCollection,
    MissingIndicator,
    RegionCoverage,
    SnapshotSummary,
    TerritoryOption,
)
from app.application.errors import UseCaseError
from app.application.live_analysis import LiveAnalysis
from app.application.scenarios import Scenario, ScenarioStore
from app.application.territories import SUPPORTED_COUNTRIES, TERRITORY_GROUPS
from app.domain.models import (
    ConstraintInput,
    MetricResult,
    NutsLevel,
    Observation,
    Profile,
    Region,
    RegionDetail,
    RegionResult,
)
from app.domain.profiles import Registry, ResolvedProfileConfig, resolve_profile
from app.domain.scoring import ALGORITHM_VERSION, DEFAULT_MIN_COVERAGE, evaluate, observation_is_valid
from app.ports.snapshots import Snapshot, SnapshotRepository

LOCATAN_WARNING = "Falta un indicador material y validado de Locatan para este perfil."
COVERAGE_WARNING = "Ninguna región alcanza la cobertura mínima con los pesos del perfil."


class AnalysisService:
    def __init__(self, registry: Registry, repository: SnapshotRepository, live: LiveAnalysis | None = None) -> None:
        self.registry = registry
        self.repository = repository
        self.live = live
        self.scenarios = ScenarioStore()
        self._territories_cache: dict[tuple[str, str, NutsLevel], list[TerritoryOption]] = {}

    def snapshot(self, snapshot_id: str | None = None) -> Snapshot:
        return self.repository.load(snapshot_id)

    def snapshot_summary(self) -> SnapshotSummary:
        manifest = self.snapshot().manifest
        return SnapshotSummary(
            snapshot_id=manifest.snapshot_id,
            created_at=manifest.created_at.isoformat(),
            geography_version=manifest.geography_version,
            metric_registry_version=manifest.metric_registry_version,
            data_mode=manifest.data_mode,
            live=self.live is not None,
            providers=manifest.providers,
            region_count=manifest.region_count,
        )

    def get_profile(self, profile_id: str) -> Profile:
        profile = self.registry.profiles.get(profile_id)
        if profile is None:
            raise UseCaseError(404, "PROFILE_NOT_FOUND", "El perfil solicitado no existe.")
        return profile

    def _availability(
        self,
        snapshot: Snapshot,
        profile: Profile,
        level: NutsLevel = 2,
    ) -> tuple[list[RegionDetail], set[str], set[str]]:
        regions = [region for region in snapshot.regions if region.level == level]
        region_ids = {region.id for region in regions}
        observations = [
            item for item in snapshot.observations
            if item.region_id in region_ids and item.metric_id in self.registry.metrics
        ]
        defaults = evaluate(
            regions,
            observations,
            profile,
            self.registry.metrics,
            as_of=snapshot.manifest.created_at.date(),
        )
        eligible_by_id = {item.region_id: item for item in defaults if item.score is not None}
        covered = {item.country_code for item in eligible_by_id.values()}
        if snapshot.manifest.data_mode == "fixture":
            return defaults, covered, covered

        material_metrics = {criterion.metric_id for criterion in profile.criteria if criterion.weight > 0}
        locatan_countries = {
            eligible_by_id[observation.region_id].country_code
            for observation in observations
            if observation.region_id in eligible_by_id
            and observation.provider == "locatan"
            and observation.metric_id in material_metrics
            and observation_is_valid(
                observation,
                self.registry.metrics[observation.metric_id],
                snapshot.manifest.created_at.date(),
            )
        }
        return defaults, covered, locatan_countries

    def territories(self, level: NutsLevel = 2, snapshot_id: str | None = None) -> list[TerritoryOption]:
        snapshot = self.snapshot(snapshot_id)
        cache_key = (snapshot.manifest.snapshot_id, self.registry.version, level)
        if not self.live and cache_key in self._territories_cache:
            return self._territories_cache[cache_key]
        geometry = self.repository.geography(snapshot)
        counts = Counter(
            feature["properties"]["country_code"]
            for feature in geometry["features"]
            if feature["properties"].get("level", 2) == level
        )
        enabled: set[str] = set(counts) if self.live else set()
        group_enabled = {group_id: False for group_id, _, _ in TERRITORY_GROUPS}
        if self.live:
            for group_id, _, group_countries in TERRITORY_GROUPS:
                group_enabled[group_id] = enabled.issuperset(group_countries)
        else:
            for profile in self.registry.profiles.values():
                _, covered, locatan = self._availability(snapshot, profile, level)
                profile_countries = covered & locatan
                enabled.update(profile_countries)
                for group_id, _, group_countries in TERRITORY_GROUPS:
                    group_enabled[group_id] |= set(group_countries).issubset(profile_countries)
        groups = [
            TerritoryOption(
                id=group_id,
                name=group_name,
                countries=list(group_countries),
                region_count=sum(counts[country] for country in group_countries),
                enabled=group_enabled[group_id],
            )
            for group_id, group_name, group_countries in TERRITORY_GROUPS
        ]
        result = [
            *groups,
            *(
                TerritoryOption(
                    id=country,
                    name=name,
                    countries=[country],
                    enabled=country in enabled,
                    region_count=counts[country],
                )
                for country, name in sorted(SUPPORTED_COUNTRIES.items(), key=lambda item: item[1])
                if counts[country]
            ),
        ]
        if not self.live:
            self._territories_cache[cache_key] = result
        return result

    def regions(
        self, countries: list[str] | None = None, level: NutsLevel = 2, snapshot_id: str | None = None
    ) -> GeoCollection:
        geometry = self.repository.geography(self.snapshot(snapshot_id))
        if countries is not None:
            selected = set(validate_countries(countries))
            geometry = {
                **geometry,
                "features": [
                    feature
                    for feature in geometry["features"]
                    if feature["properties"].get("level", 2) == level
                    and feature["properties"]["country_code"] in selected
                ],
            }
        else:
            geometry = {
                **geometry,
                "features": [
                    feature for feature in geometry["features"]
                    if feature["properties"].get("level", 2) == level
                ],
            }
        return GeoCollection.model_validate(geometry)

    def coverage(
        self,
        profile_id: str,
        countries: list[str],
        level: NutsLevel = 2,
        snapshot_id: str | None = None,
        subtype_id: str | None = None,
        sustainability_enabled: bool = True,
    ) -> Coverage:
        base_profile = self.get_profile(profile_id)
        try:
            resolved = resolve_profile(
                base_profile,
                self.registry.metrics,
                subtype_id=subtype_id,
                sustainability_enabled=sustainability_enabled,
            )
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        profile = resolved.profile
        countries = validate_countries(countries)
        snapshot = self.snapshot(snapshot_id)
        defaults, covered, locatan = self._availability(snapshot, profile, level)
        selected = set(countries)
        items = [item for item in defaults if item.country_code in selected]
        warnings = []
        if selected - covered:
            warnings.append(COVERAGE_WARNING)
        if snapshot.manifest.data_mode == "real" and (selected & covered) - locatan:
            warnings.append(LOCATAN_WARNING)
        return Coverage(
            profile_id=profile_id,
            subtype_id=subtype_id,
            sustainability_enabled=sustainability_enabled,
            countries=countries,
            level=level,
            region_count=len(items),
            eligible_regions=sum(item.score is not None and item.country_code in locatan for item in items),
            mean_coverage=sum(item.data_coverage for item in items) / len(items) if items else 0,
            min_data_coverage=DEFAULT_MIN_COVERAGE,
            enabled=selected.issubset(covered & locatan),
            data_mode=snapshot.manifest.data_mode,
            warnings=warnings,
            snapshot_id=snapshot.manifest.snapshot_id,
            regions=[
                RegionCoverage(
                    region_id=item.region_id, data_coverage=item.data_coverage,
                    eligible=item.score is not None and item.country_code in locatan,
                    missing_metrics=[
                        MissingIndicator(
                            metric_id=metric.metric_id, label=metric.label,
                            status=metric.status, quality_flags=metric.quality_flags,
                        )
                        for metric in item.metrics if metric.metric_id in item.missing_metrics
                    ],
                )
                for item in items
            ],
        )

    def _resolve_request(self, request: AnalysisRequest) -> tuple[ResolvedProfileConfig, list[ConstraintInput]]:
        base_profile = self.get_profile(request.profile_id)
        try:
            resolved = resolve_profile(
                base_profile,
                self.registry.metrics,
                subtype_id=request.subtype_id,
                answers=request.answers,
                sustainability_enabled=request.sustainability_enabled,
            )
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        derived = resolved.derived_constraints if request.use_questionnaire_constraints else []
        explicit_keys = {(rule.metric_id, rule.operator) for rule in request.constraints}
        constraints = sorted(
            [
                *request.constraints,
                *(rule for rule in derived if (rule.metric_id, rule.operator) not in explicit_keys),
            ],
            key=lambda rule: (rule.metric_id, rule.operator),
        )
        return resolved, constraints

    async def analyze_request(self, request: AnalysisRequest, *, analysis_id: str | None = None) -> Analysis:
        if self.live is None:
            return self.analyze(request)
        resolved, constraints = self._resolve_request(request)
        profile = resolved.profile
        countries = validate_countries(request.territory.countries)
        snapshot = self.snapshot(request.snapshot_id)
        weights = request.weights
        if weights is None:
            weights = resolved.weights
        try:
            # Validate all user inputs before sending requests upstream.
            evaluate([], [], profile, self.registry.metrics, weights=weights, constraints=constraints)
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        if request.min_data_coverage < DEFAULT_MIN_COVERAGE:
            raise UseCaseError(422, "INVALID_ANALYSIS", "El análisis en vivo exige una cobertura mínima del 45 %.")
        requested = {metric for metric, weight in weights.items() if weight > 0}
        requested.update(rule.metric_id for rule in constraints)
        # NUTS 3 is the source resolution for live data. NUTS 2 responses are
        # rolled up from their NUTS 3 children after scoring.
        nuts3_regions = [
            region for region in snapshot.regions
            if region.country_code in countries and region.level == 3
        ]
        missing_countries = set(countries) - {region.country_code for region in nuts3_regions}
        if missing_countries:
            names = ", ".join(SUPPORTED_COUNTRIES[code] for code in sorted(missing_countries))
            raise UseCaseError(422, "INSUFFICIENT_GEOGRAPHY", f"No hay geometría NUTS 3 para: {names}.")
        observations = await self.live.collect(requested, nuts3_regions)
        return self.analyze(request, live_observations=observations, analysis_id=analysis_id)

    async def refresh_analysis(self, analysis_id: str) -> Analysis:
        scenario = self.scenario(analysis_id)
        if not scenario.analysis.live:
            return scenario.analysis
        return await self.analyze_request(scenario.request, analysis_id=analysis_id)

    def analyze(
        self,
        request: AnalysisRequest,
        *,
        live_observations: list[Observation] | None = None,
        analysis_id: str | None = None,
    ) -> Analysis:
        resolved, constraints = self._resolve_request(request)
        profile = resolved.profile
        countries = validate_countries(request.territory.countries)
        level = request.territory.level
        snapshot = self.snapshot(request.snapshot_id)
        if live_observations is not None and request.min_data_coverage < DEFAULT_MIN_COVERAGE:
            raise UseCaseError(422, "INVALID_ANALYSIS", "El análisis en vivo exige una cobertura mínima del 45 %.")
        if live_observations is None:
            _, covered, locatan = self._availability(snapshot, profile, level)
            if not set(countries).issubset(covered & locatan):
                raise UseCaseError(422, "UNSUPPORTED_TERRITORY", "El territorio no tiene cobertura suficiente para este perfil.")
        weights = request.weights
        if weights is None:
            weights = resolved.weights
        weights = dict(sorted(weights.items()))
        score_level: NutsLevel = 3 if live_observations is not None else level
        separate_nuts3 = False
        if live_observations is None and level == 2:
            weighted_metrics = {metric_id for metric_id, weight in weights.items() if weight > 0}
            requested_metrics = weighted_metrics | {rule.metric_id for rule in constraints}
            nuts2_ids = {
                region.id for region in snapshot.regions
                if region.country_code in countries and region.level == 2
            }
            nuts3_ids = {
                region.id for region in snapshot.regions
                if region.country_code in countries and region.level == 3
            }
            has_nuts2_observations = any(
                item.region_id in nuts2_ids
                and item.metric_id in requested_metrics
                and item.status == "ok"
                and item.value is not None
                for item in snapshot.observations
            )
            has_nuts3_observations = any(
                item.region_id in nuts3_ids
                and item.metric_id in requested_metrics
                and item.status == "ok"
                and item.value is not None
                for item in snapshot.observations
            )
            if has_nuts3_observations and not has_nuts2_observations:
                score_level = 3
            elif has_nuts3_observations and has_nuts2_observations:
                separate_nuts3 = True
        regions = [
            region for region in snapshot.regions
            if region.country_code in countries and region.level == score_level
        ]
        region_ids = {region.id for region in regions}
        observations = live_observations if live_observations is not None else [
            item for item in snapshot.observations
            if item.region_id in region_ids and item.metric_id in self.registry.metrics
        ]
        now = datetime.now(UTC)
        as_of_date = now.date() if live_observations is not None else snapshot.manifest.created_at.date()
        try:
            details = evaluate(
                regions,
                observations,
                profile,
                self.registry.metrics,
                weights=weights,
                constraints=constraints,
                min_data_coverage=request.min_data_coverage,
                as_of=as_of_date,
                free_locatan=live_observations is not None,
            )
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        child_details = details if score_level == 3 and level == 2 else []
        subregion_results = []
        if child_details:
            subregion_results = [RegionResult.model_validate(item, from_attributes=True) for item in child_details]
            parents = [
                region for region in snapshot.regions
                if region.country_code in countries and region.level == 2
            ]
            details = _aggregate_nuts3_to_nuts2(parents, details)
        elif separate_nuts3:
            nuts3_regions = [
                region for region in snapshot.regions
                if region.country_code in countries and region.level == 3
            ]
            nuts3_ids_set = {region.id for region in nuts3_regions}
            nuts3_obs = [
                item for item in snapshot.observations
                if item.region_id in nuts3_ids_set and item.metric_id in self.registry.metrics
            ]
            child_details = evaluate(
                nuts3_regions,
                nuts3_obs,
                profile,
                self.registry.metrics,
                weights=weights,
                constraints=constraints,
                min_data_coverage=request.min_data_coverage,
                as_of=as_of_date,
                free_locatan=False,
            )
            subregion_results = [RegionResult.model_validate(item, from_attributes=True) for item in child_details]
        if snapshot.manifest.data_mode == "real":
            details = _rank_details(details)
            child_details = _rank_details(child_details)
            subregion_results = [RegionResult.model_validate(item, from_attributes=True) for item in child_details]
        fetched_at = max(
            (item.fetched_at for item in observations if item.status == "ok" and item.fetched_at is not None),
            default=None,
        ) if live_observations is not None else None
        analysis = Analysis(
            analysis_id=analysis_id or uuid4().hex,
            snapshot_id=snapshot.manifest.snapshot_id,
            profile_id=profile.id,
            subtype_id=request.subtype_id,
            sustainability_enabled=request.sustainability_enabled,
            profile_version=profile.version,
            algorithm_version=ALGORITHM_VERSION,
            data_mode=snapshot.manifest.data_mode,
            level=level,
            live=live_observations is not None,
            fetched_at=fetched_at.isoformat() if fetched_at else None,
            subregion_results=subregion_results,
            results=[RegionResult.model_validate(item, from_attributes=True) for item in details],
        )
        canonical = request.model_copy(
            update={
                "territory": request.territory.model_copy(update={"countries": countries}),
                "snapshot_id": analysis.snapshot_id,
                "weights": weights,
                "constraints": constraints,
            }
        )
        detail_lookup = {item.region_id: item for item in details}
        detail_lookup.update({item.region_id: item for item in child_details})
        self.scenarios.put(Scenario(canonical, analysis, detail_lookup))
        return analysis

    def scenario(self, analysis_id: str) -> Scenario:
        scenario = self.scenarios.get(analysis_id)
        if scenario is None:
            raise UseCaseError(404, "ANALYSIS_NOT_FOUND", "El análisis no está disponible.")
        return scenario

    def detail(self, analysis_id: str, region_id: str) -> RegionDetail:
        detail = self.scenario(analysis_id).details.get(region_id)
        if detail is None:
            raise UseCaseError(404, "REGION_NOT_FOUND", "La región no pertenece al análisis.")
        return detail


def _rank_details(details: list[RegionDetail]) -> list[RegionDetail]:
    ordered = sorted(
        details,
        key=lambda item: (
            {"compatible": 0, "unverified": 1, "incompatible": 2}[item.constraint_status],
            item.score is None,
            -item.score_min,
            item.region_id,
        ),
    )
    ranks = {
        item.region_id: rank
        for rank, item in enumerate((item for item in ordered if item.score is not None), start=1)
    }
    return [item.model_copy(update={"rank": ranks.get(item.region_id, 0)}) for item in details]


def _aggregate_nuts3_to_nuts2(
    parents: list[Region], child_details: list[RegionDetail],
) -> list[RegionDetail]:
    children_by_parent: dict[str, list[RegionDetail]] = defaultdict(list)
    for child in child_details:
        parent_id = child.region_id[:-1]
        children_by_parent[parent_id].append(child)

    aggregated = []
    for parent in parents:
        children = children_by_parent[parent.id]
        scored = [child for child in children if child.score is not None]
        if scored:
            score = fmean(child.score for child in scored if child.score is not None)
            op_scores = [child.operational_score for child in scored if child.operational_score is not None]
            sust_scores = [child.sustainability_score for child in scored if child.sustainability_score is not None]
            operational_score = fmean(op_scores) if op_scores else None
            sustainability_score = fmean(sust_scores) if sust_scores else None
            sustainability_weight = fmean(child.sustainability_weight for child in scored)
            constraint_status = (
                "incompatible" if any(child.constraint_status == "incompatible" for child in scored)
                else "unverified" if len(scored) != len(children)
                or any(child.constraint_status == "unverified" for child in scored)
                else "compatible"
            )
            status = (
                "complete" if len(scored) == len(children)
                and all(child.status == "complete" for child in scored)
                else "provisional"
            )
        else:
            score = None
            operational_score = None
            sustainability_score = None
            sustainability_weight = 0.0
            constraint_status = "unverified"
            status = "insufficient_data"

        children_by_metric: dict[str, list[MetricResult]] = defaultdict(list)
        for child in scored:
            for metric in child.metrics:
                children_by_metric[metric.metric_id].append(metric)
        metrics = []
        for _, items in sorted(children_by_metric.items()):
            raw_values = [item.raw_value for item in items if item.raw_value is not None]
            utilities = [item.utility for item in items if item.utility is not None]
            contributions = [item.contribution_points for item in items if item.contribution_points is not None]
            coverage = [item.spatial_coverage for item in items if item.spatial_coverage is not None]
            urls = {item.source_url for item in items if item.source_url}
            licences = sorted({item.licence for item in items if item.licence})
            attributions = sorted({item.attribution for item in items if item.attribution})
            vintages = {item.dataset_vintage for item in items if item.dataset_vintage}
            raw_value = fmean(raw_values) if raw_values else None
            flags = {flag for item in items for flag in item.quality_flags} | {"nuts3_aggregated"}
            metrics.append(items[0].model_copy(update={
                "raw_value": raw_value,
                "utility": fmean(utilities) if utilities else None,
                "contribution_points": fmean(contributions) if contributions else None,
                "spatial_coverage": fmean(coverage) if coverage else None,
                "status": "ok" if raw_value is not None else "absent",
                "provider": "locatan",
                "source": "Promedio de subregiones NUTS 3",
                "source_url": next(iter(urls)) if len(urls) == 1 else None,
                "licence": "; ".join(licences) or None,
                "attribution": " · ".join(attributions) or None,
                "dataset_vintage": next(iter(vintages)) if len(vintages) == 1 else None,
                "fetched_at": max((item.fetched_at for item in items if item.fetched_at), default=None),
                "quality_flags": sorted(flags),
            }))

        child_count = len(children)
        scored_count = len(scored)
        mean_coverage = fmean(child.data_coverage for child in children) if children else 0.0
        message = (
            f"Puntuación media de {scored_count} de {child_count} subregiones NUTS 3 evaluables."
            if scored_count else "No hay subregiones NUTS 3 con cobertura suficiente para puntuar esta región."
        )
        warnings = [] if scored_count == child_count and child_count else [message]
        diagnostics = sorted({diagnostic for child in children for diagnostic in child.coverage_diagnostics})
        if diagnostics:
            warnings.extend(_diagnostic_messages(diagnostics))
        aggregated.append(RegionDetail(
            region_id=parent.id,
            name=parent.name,
            country_code=parent.country_code,
            rank=0,
            score=score,
            operational_score=operational_score,
            sustainability_score=sustainability_score,
            sustainability_weight=sustainability_weight,
            score_min=fmean(child.score_min for child in children) if children else 0.0,
            score_max=fmean(child.score_max for child in children) if children else 0.0,
            data_coverage=mean_coverage,
            constraint_status=constraint_status,
            status=status,
            missing_metrics=sorted({metric for child in children for metric in child.missing_metrics}),
            warnings=warnings,
            coverage_diagnostics=diagnostics,
            metrics=metrics,
            constraints=[],
            explanations=[message],
        ))
    return aggregated


def _diagnostic_messages(diagnostics: list[str]) -> list[str]:
    reasons = {item.rsplit(":", 1)[-1] for item in diagnostics}
    messages = []
    groups = (
        ({"absent", "out_of_coverage"}, "La API no encontró datos para parte de las subregiones."),
        ({"unmapped"}, "Algunos criterios no tienen un dato regional equivalente integrado de Locatan."),
        ({"failed", "fetch_error", "fetch_error_network", "fetch_error_missing_result"},
         "Fallaron algunas consultas a la API; vuelve a intentarlo."),
        ({"fetch_error_timeout"}, "Algunos lotes se iniciaron y agotaron el tiempo de espera."),
        ({"fetch_error_not_sent"}, "Algunos lotes quedaron sin enviar al alcanzar el plazo del análisis."),
        ({"cache_pending"}, "Hay puntos pendientes de descarga en segundo plano."),
        ({"stale"}, "Algunos datos son demasiado antiguos para el análisis."),
        ({"missing_source", "missing_source_url", "missing_fetched_at", "missing_vintage"},
         "Algunas respuestas no incluyen fuente, enlace o fecha de origen."),
        ({"invalid", "invalid_response", "invalid_value", "invalid_vintage", "future_dated"},
         "Algunas respuestas se descartaron por tener valores incompletos o incompatibles."),
        ({"insufficient_coverage"}, "Algunas subregiones no alcanzan la cobertura espacial mínima del indicador."),
    )
    for codes, message in groups:
        if reasons & codes:
            messages.append(message)
    http_errors = sorted(
        reason.removeprefix("fetch_error_")
        for reason in reasons if reason.startswith("fetch_error_http_")
    )
    if http_errors:
        messages.append("La API devolvió errores HTTP: " + ", ".join(http_errors) + ".")
    return messages


def validate_countries(countries: list[str]) -> list[str]:
    if not countries or len(countries) != len(set(countries)):
        raise UseCaseError(422, "INVALID_TERRITORY", "Selecciona países sin duplicados.")
    if set(countries) - SUPPORTED_COUNTRIES.keys():
        raise UseCaseError(422, "UNSUPPORTED_TERRITORY", "Selecciona un país con geometría NUTS disponible.")
    return sorted(countries)

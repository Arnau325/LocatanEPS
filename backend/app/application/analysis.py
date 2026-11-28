from collections import Counter
from datetime import UTC, datetime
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
from app.application.territories import EU_COUNTRIES
from app.domain.models import Observation, Profile, RegionDetail, RegionResult
from app.domain.profiles import Registry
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
    ) -> tuple[list[RegionDetail], set[str], set[str]]:
        defaults = evaluate(
            snapshot.regions,
            snapshot.observations,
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
            for observation in snapshot.observations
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

    def territories(self, snapshot_id: str | None = None) -> list[TerritoryOption]:
        snapshot = self.snapshot(snapshot_id)
        geometry = self.repository.geography(snapshot)
        counts = Counter(feature["properties"]["country_code"] for feature in geometry["features"])
        if self.live:
            return [TerritoryOption(id="ES", name="España", countries=["ES"], enabled=True, region_count=counts["ES"])]
        enabled: set[str] = set()
        europe_enabled = False
        for profile in self.registry.profiles.values():
            _, covered, locatan = self._availability(snapshot, profile)
            profile_countries = covered & locatan
            enabled.update(profile_countries)
            europe_enabled |= set(EU_COUNTRIES).issubset(profile_countries)
        europe = TerritoryOption(
            id="EU27",
            name="Unión Europea (UE-27)",
            countries=list(EU_COUNTRIES),
            region_count=sum(counts.values()),
            enabled=europe_enabled,
        )
        return [
            europe,
            *(
                TerritoryOption(
                    id=country,
                    name=name,
                    countries=[country],
                    enabled=country in enabled,
                    region_count=counts[country],
                )
                for country, name in sorted(EU_COUNTRIES.items(), key=lambda item: item[1])
                if counts[country]
            ),
        ]

    def regions(
        self, countries: list[str] | None = None, snapshot_id: str | None = None
    ) -> GeoCollection:
        geometry = self.repository.geography(self.snapshot(snapshot_id))
        if countries is not None:
            selected = set(validate_countries(countries))
            geometry = {
                **geometry,
                "features": [
                    feature
                    for feature in geometry["features"]
                    if feature["properties"]["country_code"] in selected
                ],
            }
        return GeoCollection.model_validate(geometry)

    def coverage(
        self, profile_id: str, countries: list[str], snapshot_id: str | None = None
    ) -> Coverage:
        profile = self.get_profile(profile_id)
        countries = validate_countries(countries)
        snapshot = self.snapshot(snapshot_id)
        defaults, covered, locatan = self._availability(snapshot, profile)
        selected = set(countries)
        items = [item for item in defaults if item.country_code in selected]
        warnings = []
        if selected - covered:
            warnings.append(COVERAGE_WARNING)
        if snapshot.manifest.data_mode == "real" and (selected & covered) - locatan:
            warnings.append(LOCATAN_WARNING)
        return Coverage(
            profile_id=profile_id,
            countries=countries,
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

    async def analyze_request(self, request: AnalysisRequest) -> Analysis:
        if self.live is None:
            return self.analyze(request)
        profile = self.get_profile(request.profile_id)
        countries = validate_countries(request.territory.countries)
        if countries != ["ES"] or not profile.id.endswith("_locatan"):
            raise UseCaseError(422, "UNSUPPORTED_TERRITORY", "El análisis en directo admite España y los perfiles Locatan.")
        snapshot = self.snapshot(request.snapshot_id)
        weights = request.weights
        if weights is None:
            weights = {criterion.metric_id: criterion.weight for criterion in profile.criteria}
        try:
            # Validate all user inputs before sending requests upstream.
            evaluate([], [], profile, self.registry.metrics, weights=weights, constraints=request.constraints)
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        if request.min_data_coverage < DEFAULT_MIN_COVERAGE:
            raise UseCaseError(422, "INVALID_ANALYSIS", "El piloto exige una cobertura mínima del 70 %.")
        requested = {metric for metric, weight in weights.items() if weight > 0}
        requested.update(rule.metric_id for rule in request.constraints)
        observations = await self.live.collect(requested, list(snapshot.regions))
        return self.analyze(request, live_observations=observations)

    def analyze(self, request: AnalysisRequest, *, live_observations: list[Observation] | None = None) -> Analysis:
        profile = self.get_profile(request.profile_id)
        countries = validate_countries(request.territory.countries)
        snapshot = self.snapshot(request.snapshot_id)
        pilot = profile.id.endswith("_locatan")
        real_pilot = pilot and snapshot.manifest.data_mode == "real"
        if pilot and request.min_data_coverage < DEFAULT_MIN_COVERAGE:
            raise UseCaseError(422, "INVALID_ANALYSIS", "El piloto exige una cobertura mínima del 70 %.")
        if live_observations is None:
            _, covered, locatan = self._availability(snapshot, profile)
            if not set(countries).issubset(covered & locatan) and not (
                real_pilot and countries == ["ES"] and any(region.country_code == "ES" for region in snapshot.regions)
            ):
                raise UseCaseError(422, "UNSUPPORTED_TERRITORY", "El territorio no tiene cobertura suficiente para este perfil.")
        regions = [region for region in snapshot.regions if region.country_code in countries]
        region_ids = {region.id for region in regions}
        observations = live_observations if live_observations is not None else [
            item for item in snapshot.observations if item.region_id in region_ids
        ]
        now = datetime.now(UTC)
        constraints = sorted(request.constraints, key=lambda rule: (rule.metric_id, rule.operator))
        weights = request.weights
        if weights is None:
            weights = {criterion.metric_id: criterion.weight for criterion in profile.criteria}
        weights = dict(sorted(weights.items()))
        try:
            details = evaluate(
                regions,
                observations,
                profile,
                self.registry.metrics,
                weights=weights,
                constraints=constraints,
                min_data_coverage=request.min_data_coverage,
                as_of=now.date() if live_observations is not None else snapshot.manifest.created_at.date(),
            )
        except ValueError as exc:
            raise UseCaseError(422, "INVALID_ANALYSIS", str(exc)) from exc
        if real_pilot and live_observations is None and not any(
            metric.provider == "locatan" and metric.utility is not None and metric.weight > 0
            for item in details for metric in item.metrics
        ):
            raise UseCaseError(422, "INSUFFICIENT_DATA", "Los criterios elegidos carecen de datos válidos de Locatan.")
        if pilot:
            rank = 0
            for item in details:
                if item.score is not None:
                    rank += 1
                item.rank = rank if item.score is not None else 0
        analysis = Analysis(
            analysis_id=uuid4().hex,
            snapshot_id=snapshot.manifest.snapshot_id,
            profile_id=profile.id,
            profile_version=profile.version,
            algorithm_version=ALGORITHM_VERSION,
            data_mode=snapshot.manifest.data_mode,
            live=live_observations is not None,
            fetched_at=now.isoformat() if live_observations is not None else None,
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
        self.scenarios.put(
            Scenario(canonical, analysis, {item.region_id: item for item in details}),
        )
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


def validate_countries(countries: list[str]) -> list[str]:
    if not countries or len(countries) != len(set(countries)):
        raise UseCaseError(422, "INVALID_TERRITORY", "Selecciona países sin duplicados.")
    if set(countries) - EU_COUNTRIES.keys():
        raise UseCaseError(422, "UNSUPPORTED_TERRITORY", "Selecciona países con código oficial UE-27.")
    return sorted(countries)

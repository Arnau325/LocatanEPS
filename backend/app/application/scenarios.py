from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock

from app.application.contracts import Analysis, AnalysisRequest
from app.domain.models import RegionDetail


@dataclass(frozen=True)
class Scenario:
    request: AnalysisRequest
    analysis: Analysis
    details: dict[str, RegionDetail]


class ScenarioStore:
    def __init__(self, capacity: int = 128) -> None:
        self.capacity = capacity
        self._entries: OrderedDict[str, Scenario] = OrderedDict()
        self._lock = Lock()

    def put(self, scenario: Scenario) -> None:
        with self._lock:
            self._entries[scenario.analysis.analysis_id] = scenario
            if len(self._entries) > self.capacity:
                self._entries.popitem(last=False)

    def get(self, analysis_id: str) -> Scenario | None:
        with self._lock:
            scenario = self._entries.get(analysis_id)
            if scenario is not None:
                self._entries.move_to_end(analysis_id)
            return scenario

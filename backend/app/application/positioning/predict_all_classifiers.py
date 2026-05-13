from __future__ import annotations

from dataclasses import dataclass

from app.core.logging import get_logger
from app.domain.positioning.classifiers import TrainingError
from app.domain.radiomap.repositories import FingerprintRepository
from app.domain.radiomap.value_objects import RSSIVector
from app.domain.zones.entities import ZoneType
from app.domain.zones.repositories import ZoneRepository
from app.infrastructure.ml import registry

log = get_logger(__name__)


@dataclass(frozen=True)
class ClassifierPrediction:
    """Результат одного классификатора (или ошибка)."""

    name: str
    display_name: str
    family: str
    family_label: str
    zone_id: int | None
    zone_type: str | None
    confidence: float | None
    error_code: str | None
    error_message: str | None


@dataclass(frozen=True)
class PredictAllResult:
    """Сводный ответ: предсказания от всех методов на одном observation."""

    predictions: list[ClassifierPrediction]
    calibration_size: int
    n_zones: int


class PredictAllClassifiersUseCase:
    """Классификация одного observation всеми классификаторами."""

    def __init__(
        self,
        fingerprint_repo: FingerprintRepository,
        zone_repo: ZoneRepository,
    ) -> None:
        self._fingerprint_repo = fingerprint_repo
        self._zone_repo = zone_repo

    async def execute(self, observation: RSSIVector) -> PredictAllResult:
        log.info("[positioning.predict_all] start")

        calibration_set = await self._fingerprint_repo.list_calibrated_all()
        zone_types = await self._build_zone_types_map()

        n_zones = len(
            {fp.zone_id for fp in calibration_set if fp.zone_id is not None}
        )

        predictions: list[ClassifierPrediction] = []
        for spec in registry.all_specs():
            classifier = spec.factory()
            try:
                classifier.train(calibration_set, zone_types)
                result = classifier.classify(observation)
                predictions.append(
                    ClassifierPrediction(
                        name=spec.name,
                        display_name=spec.display_name,
                        family=spec.family,
                        family_label=spec.family_label,
                        zone_id=result.zone_id,
                        zone_type=result.zone_type.value,
                        confidence=float(result.confidence),
                        error_code=None,
                        error_message=None,
                    )
                )
            except TrainingError as exc:
                log.warning(
                    "[positioning.predict_all] classifier failed",
                    classifier=spec.name,
                    code=exc.code,
                )
                predictions.append(
                    ClassifierPrediction(
                        name=spec.name,
                        display_name=spec.display_name,
                        family=spec.family,
                        family_label=spec.family_label,
                        zone_id=None,
                        zone_type=None,
                        confidence=None,
                        error_code=exc.code,
                        error_message=exc.message,
                    )
                )

        log.info(
            "[positioning.predict_all] done",
            n_methods=len(predictions),
            calibration_size=len(calibration_set),
        )
        return PredictAllResult(
            predictions=predictions,
            calibration_size=len(calibration_set),
            n_zones=n_zones,
        )

    async def _build_zone_types_map(self) -> dict[int, ZoneType]:
        zones = await self._zone_repo.list(limit=1000, offset=0)
        return {zone.id: zone.type for zone in zones}

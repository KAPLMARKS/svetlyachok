from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold

from app.core.logging import get_logger
from app.domain.positioning.classifiers import TrainingError
from app.domain.radiomap.entities import Fingerprint
from app.domain.radiomap.repositories import FingerprintRepository
from app.domain.zones.entities import ZoneType
from app.domain.zones.repositories import ZoneRepository
from app.infrastructure.ml import registry

log = get_logger(__name__)

# Минимум фолдов для CV. Меньше 2 — это уже не cross-validation.
MIN_FOLDS: int = 2

# Желаемое количество фолдов. Если в самой малочисленной зоне
# окажется меньше точек — сократим до min(k, min_per_zone).
DEFAULT_K_FOLDS: int = 5

# Random seed для StratifiedKFold — фиксирован для воспроизводимости
# результатов между запусками (требование ISO/IEC 18305).
RANDOM_STATE: int = 42


@dataclass(frozen=True)
class MethodMetrics:
    """Сводные метрики одного классификатора по результату k-fold CV.

    `inference_time_ms_avg` — среднее на одно предсказание (микро-измерение).
    `train_time_ms_avg` — среднее на один fold.
    `confusion_matrix` — N×N int-массив; первая ось = true zone, вторая = predicted.
    `zone_id_order` — порядок индексов в confusion_matrix (по возрастанию zone_id).
    """

    name: str
    display_name: str
    family: str
    family_label: str
    accuracy: float
    precision_macro: float
    recall_macro: float
    f1_macro: float
    confusion_matrix: list[list[int]]
    zone_id_order: list[int]
    train_time_ms_avg: float
    inference_time_ms_avg: float
    n_predictions: int
    error_code: str | None
    error_message: str | None


@dataclass(frozen=True)
class EvaluateResult:
    """Сводный результат: метрики по всем методам + параметры эксперимента."""

    methods: list[MethodMetrics]
    n_calibration_samples: int
    n_zones: int
    n_folds_used: int
    notes: list[str]


class EvaluateClassifiersUseCase:
    """Прогон k-fold CV для всех зарегистрированных классификаторов."""

    def __init__(
        self,
        fingerprint_repo: FingerprintRepository,
        zone_repo: ZoneRepository,
    ) -> None:
        self._fingerprint_repo = fingerprint_repo
        self._zone_repo = zone_repo

    async def execute(self, k_folds: int = DEFAULT_K_FOLDS) -> EvaluateResult:
        log.info("[positioning.evaluate] start", k_folds=k_folds)

        calibration_set = await self._fingerprint_repo.list_calibrated_all()
        zone_types = await self._build_zone_types_map()

        if not calibration_set:
            raise TrainingError(
                code="empty_calibration_set",
                message="Калибровочная выборка пуста — нечего оценивать",
            )

        # Все валидные fingerprint'ы должны иметь zone_id.
        for fp in calibration_set:
            if fp.zone_id is None:
                raise TrainingError(
                    code="invalid_calibration",
                    message=f"Калибровочный fingerprint id={fp.id} без zone_id",
                )

        per_zone_counts = Counter(
            fp.zone_id for fp in calibration_set if fp.zone_id is not None
        )
        min_per_zone = min(per_zone_counts.values())

        # StratifiedKFold требует n_splits ≤ количества элементов в
        # самом малом классе. Подгоняем k под доступные данные.
        actual_k = max(MIN_FOLDS, min(k_folds, min_per_zone))
        if min_per_zone < MIN_FOLDS:
            raise TrainingError(
                code="insufficient_calibration_points",
                message=(
                    f"В самой малочисленной зоне всего {min_per_zone} точек — "
                    f"для k-fold CV нужно минимум {MIN_FOLDS}."
                ),
                details={"per_zone_counts": dict(per_zone_counts)},
            )

        notes: list[str] = []
        if actual_k < k_folds:
            notes.append(
                f"k уменьшен с {k_folds} до {actual_k}: в самой малочисленной "
                f"зоне всего {min_per_zone} точек."
            )

        zone_id_order = sorted(set(per_zone_counts.keys()))

        labels_array = np.array(
            [fp.zone_id for fp in calibration_set], dtype=np.int64
        )
        skf = StratifiedKFold(
            n_splits=actual_k, shuffle=True, random_state=RANDOM_STATE
        )

        methods: list[MethodMetrics] = []
        for spec in registry.all_specs():
            log.info("[positioning.evaluate] method start", classifier=spec.name)
            metrics = self._evaluate_single(
                calibration_set=calibration_set,
                labels=labels_array,
                spec=spec,
                zone_types=zone_types,
                zone_id_order=zone_id_order,
                skf=skf,
            )
            methods.append(metrics)
            log.info(
                "[positioning.evaluate] method done",
                classifier=spec.name,
                accuracy=metrics.accuracy,
                f1_macro=metrics.f1_macro,
                error=metrics.error_code,
            )

        n_zones = len(zone_id_order)
        log.info(
            "[positioning.evaluate] done",
            n_methods=len(methods),
            calibration_size=len(calibration_set),
            n_zones=n_zones,
            k_folds=actual_k,
        )
        return EvaluateResult(
            methods=methods,
            n_calibration_samples=len(calibration_set),
            n_zones=n_zones,
            n_folds_used=actual_k,
            notes=notes,
        )

    def _evaluate_single(
        self,
        calibration_set: list[Fingerprint],
        labels: np.ndarray,
        spec: registry.ClassifierSpec,
        zone_types: dict[int, ZoneType],
        zone_id_order: list[int],
        skf: StratifiedKFold,
    ) -> MethodMetrics:
        """k-fold CV одного классификатора. Не пробрасывает TrainingError —
        упаковывает в `error_code`/`error_message`, чтобы один сломанный
        метод не валил всю серию."""
        train_times: list[float] = []
        infer_times: list[float] = []
        all_y_true: list[int] = []
        all_y_pred: list[int] = []
        error_code: str | None = None
        error_message: str | None = None
        try:
            for train_idx, test_idx in skf.split(np.zeros(len(labels)), labels):
                train_set = [calibration_set[i] for i in train_idx]
                test_set = [calibration_set[i] for i in test_idx]

                classifier = spec.factory()
                t0 = time.perf_counter()
                classifier.train(train_set, zone_types)
                train_times.append((time.perf_counter() - t0) * 1000.0)

                for fp in test_set:
                    t1 = time.perf_counter()
                    cls = classifier.classify(fp.rssi_vector)
                    infer_times.append((time.perf_counter() - t1) * 1000.0)
                    # fp.zone_id != None уже проверен на уровне execute.
                    assert fp.zone_id is not None
                    all_y_true.append(fp.zone_id)
                    all_y_pred.append(cls.zone_id)
        except TrainingError as exc:
            error_code = exc.code
            error_message = exc.message

        if not all_y_pred:
            return MethodMetrics(
                name=spec.name,
                display_name=spec.display_name,
                family=spec.family,
                family_label=spec.family_label,
                accuracy=0.0,
                precision_macro=0.0,
                recall_macro=0.0,
                f1_macro=0.0,
                confusion_matrix=[
                    [0] * len(zone_id_order) for _ in zone_id_order
                ],
                zone_id_order=zone_id_order,
                train_time_ms_avg=(
                    float(np.mean(train_times)) if train_times else 0.0
                ),
                inference_time_ms_avg=0.0,
                n_predictions=0,
                error_code=error_code or "no_predictions",
                error_message=(
                    error_message
                    or "Классификатор не вернул ни одного предсказания"
                ),
            )

        y_true = np.array(all_y_true)
        y_pred = np.array(all_y_pred)

        cm = confusion_matrix(y_true, y_pred, labels=zone_id_order)
        return MethodMetrics(
            name=spec.name,
            display_name=spec.display_name,
            family=spec.family,
            family_label=spec.family_label,
            accuracy=float(accuracy_score(y_true, y_pred)),
            # zero_division=0 — если класс ни разу не предсказан, метрика 0.
            precision_macro=float(
                precision_score(
                    y_true, y_pred, average="macro", zero_division=0
                )
            ),
            recall_macro=float(
                recall_score(
                    y_true, y_pred, average="macro", zero_division=0
                )
            ),
            f1_macro=float(
                f1_score(y_true, y_pred, average="macro", zero_division=0)
            ),
            confusion_matrix=cm.tolist(),
            zone_id_order=zone_id_order,
            train_time_ms_avg=(
                float(np.mean(train_times)) if train_times else 0.0
            ),
            inference_time_ms_avg=(
                float(np.mean(infer_times)) if infer_times else 0.0
            ),
            n_predictions=len(all_y_pred),
            error_code=error_code,
            error_message=error_message,
        )

    async def _build_zone_types_map(self) -> dict[int, ZoneType]:
        zones = await self._zone_repo.list(limit=1000, offset=0)
        return {zone.id: zone.type for zone in zones}

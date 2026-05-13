from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

_RSSI_VECTOR_FIELD = Annotated[
    dict[str, int],
    Field(
        description="Карта BSSID → dBm. BSSID нормализуется на сервере.",
        min_length=1,
        max_length=200,
        examples=[{"AA:BB:CC:DD:EE:01": -45, "AA:BB:CC:DD:EE:02": -67}],
    ),
]


class ClassifyRequest(BaseModel):
    """POST /api/v1/positioning/classify — классифицировать RSSI-вектор."""

    model_config = ConfigDict(extra="forbid")

    rssi_vector: _RSSI_VECTOR_FIELD


class ClassifyResponse(BaseModel):
    """Результат классификации.

    `classifier_name` показывает, какая реализация дала ответ
    (`wknn` / `random_forest`). На пилоте используется одна
    конфигурация, но клиенту полезно знать — для логирования и A/B.
    """

    model_config = ConfigDict(extra="forbid")

    zone_id: int
    zone_type: str
    confidence: float
    classifier_name: str


# ─── Сравнение методов (admin-only) ──────────────────────────────────────────


class PredictAllRequest(BaseModel):
    """POST /api/v1/positioning/predict-all — предсказать всеми методами."""

    model_config = ConfigDict(extra="forbid")

    rssi_vector: _RSSI_VECTOR_FIELD


class ClassifierPredictionDTO(BaseModel):
    """Одно предсказание (или ошибка) от конкретного метода."""

    model_config = ConfigDict(extra="forbid")

    name: str
    display_name: str
    family: str
    family_label: str
    zone_id: int | None
    zone_type: str | None
    confidence: float | None
    error_code: str | None
    error_message: str | None


class PredictAllResponse(BaseModel):
    """Сводный ответ side-by-side."""

    model_config = ConfigDict(extra="forbid")

    predictions: list[ClassifierPredictionDTO]
    calibration_size: int
    n_zones: int


class EvaluateRequest(BaseModel):
    """POST /api/v1/positioning/evaluate — k-fold CV сравнение."""

    model_config = ConfigDict(extra="forbid")

    k_folds: int = Field(
        default=5,
        ge=2,
        le=10,
        description=(
            "Количество фолдов в StratifiedKFold. Если в малочисленной "
            "зоне меньше точек, чем k — k будет уменьшен автоматически."
        ),
    )


class MethodMetricsDTO(BaseModel):
    """Метрики одного классификатора по итогам CV."""

    model_config = ConfigDict(extra="forbid")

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


class EvaluateResponse(BaseModel):
    """Полный отчёт сравнения."""

    model_config = ConfigDict(extra="forbid")

    methods: list[MethodMetricsDTO]
    n_calibration_samples: int
    n_zones: int
    n_folds_used: int
    notes: list[str]

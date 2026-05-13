from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.positioning.classifiers import PositionClassifier
from app.infrastructure.ml.cell_of_origin_classifier import CellOfOriginClassifier
from app.infrastructure.ml.gaussian_bayesian_classifier import (
    GaussianBayesianClassifier,
)
from app.infrastructure.ml.random_forest_classifier import RandomForestClassifierImpl
from app.infrastructure.ml.wknn_classifier import WknnClassifier


@dataclass(frozen=True)
class ClassifierSpec:
    """Метаданные классификатора для сравнительной таблицы.

    `display_name` и `family_label` идут наружу в API и в UI;
    `factory` — фабрика, создающая чистый instance для k-fold.
    """

    name: str
    display_name: str
    family: str
    family_label: str
    factory: Callable[[], PositionClassifier]


_REGISTRY: tuple[ClassifierSpec, ...] = (
    ClassifierSpec(
        name="cell_of_origin",
        display_name="Cell of Origin",
        family="proximity",
        family_label="Proximity (зональный)",
        factory=CellOfOriginClassifier,
    ),
    ClassifierSpec(
        name="wknn",
        display_name="WKNN",
        family="fingerprinting_deterministic",
        family_label="Fingerprinting · Deterministic",
        factory=WknnClassifier,
    ),
    ClassifierSpec(
        name="gaussian_bayesian",
        display_name="Gaussian Bayesian",
        family="fingerprinting_probabilistic",
        family_label="Fingerprinting · Probabilistic",
        factory=GaussianBayesianClassifier,
    ),
    ClassifierSpec(
        name="random_forest",
        display_name="Random Forest",
        family="fingerprinting_ml",
        family_label="Fingerprinting · ML supervised",
        factory=RandomForestClassifierImpl,
    ),
)

_BY_NAME: dict[str, ClassifierSpec] = {spec.name: spec for spec in _REGISTRY}


def all_specs() -> tuple[ClassifierSpec, ...]:
    """Все зарегистрированные классификаторы в порядке таксономии."""
    return _REGISTRY


def get_spec(name: str) -> ClassifierSpec:
    """Спека по имени или KeyError, если классификатор неизвестен."""
    if name not in _BY_NAME:
        raise KeyError(
            f"Неизвестный классификатор '{name}'. "
            f"Доступны: {sorted(_BY_NAME.keys())}"
        )
    return _BY_NAME[name]


def build(name: str) -> PositionClassifier:
    """Создаёт новый instance классификатора по имени."""
    return get_spec(name).factory()


def all_names() -> list[str]:
    """Список имён в порядке таксономии — для UI."""
    return [spec.name for spec in _REGISTRY]

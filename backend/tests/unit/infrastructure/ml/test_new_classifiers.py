from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain.positioning.classifiers import TrainingError
from app.domain.radiomap.entities import Fingerprint
from app.domain.radiomap.value_objects import RSSIVector
from app.domain.zones.entities import ZoneType
from app.infrastructure.ml import registry
from app.infrastructure.ml.cell_of_origin_classifier import (
    CellOfOriginClassifier,
)
from app.infrastructure.ml.gaussian_bayesian_classifier import (
    GaussianBayesianClassifier,
)

pytestmark = pytest.mark.unit


def _synthetic_calibration() -> tuple[list[Fingerprint], dict[int, ZoneType]]:
    """4 зоны × 5 калибровочных точек.

    Каждая зона имеет «свой» сильный AP — для CoO это даёт чистую
    разделимость по сильнейшему AP. Дополнительный AP-«фон» одинаков
    в зонах с разной силой — это то, на чём fingerprinting-методы
    выигрывают у CoO.
    """
    zone_aps = {
        1: "AA:BB:CC:DD:EE:01",
        2: "AA:BB:CC:DD:EE:02",
        3: "AA:BB:CC:DD:EE:03",
        4: "AA:BB:CC:DD:EE:04",
    }
    zone_types = {
        1: ZoneType.WORKPLACE,
        2: ZoneType.CORRIDOR,
        3: ZoneType.MEETING_ROOM,
        4: ZoneType.OUTSIDE_OFFICE,
    }
    fps = []
    for zid, dominant_ap in zone_aps.items():
        for i in range(5):
            # В зоне zid её dominant_ap самый сильный (~ -45 dBm),
            # остальные AP видны слабее (~ -80 dBm).
            samples: dict[str, int] = {}
            for other_zid, other_ap in zone_aps.items():
                samples[other_ap] = -45 - i if other_zid == zid else -80
            fps.append(
                Fingerprint(
                    id=0,
                    employee_id=None,
                    zone_id=zid,
                    is_calibration=True,
                    captured_at=datetime.now(tz=UTC),
                    device_id=None,
                    rssi_vector=RSSIVector(samples),
                    sample_count=1,
                )
            )
    return fps, zone_types


# ─── Cell of Origin ──────────────────────────────────────────────────────────


def test_coo_train_and_classify() -> None:
    fps, zone_types = _synthetic_calibration()
    clf = CellOfOriginClassifier()
    clf.train(fps, zone_types)

    # observation: AP зоны 2 сильнее всех → должна быть зона 2
    result = clf.classify(
        RSSIVector(
            {
                "AA:BB:CC:DD:EE:01": -80,
                "AA:BB:CC:DD:EE:02": -42,
                "AA:BB:CC:DD:EE:03": -80,
                "AA:BB:CC:DD:EE:04": -80,
            }
        )
    )
    assert result.zone_id == 2
    assert result.zone_type == ZoneType.CORRIDOR
    assert result.classifier_name == "cell_of_origin"
    assert 0.0 <= float(result.confidence) <= 1.0


def test_coo_classifies_each_zone_by_strongest_ap() -> None:
    fps, zone_types = _synthetic_calibration()
    clf = CellOfOriginClassifier()
    clf.train(fps, zone_types)

    aps = [
        (1, "AA:BB:CC:DD:EE:01"),
        (2, "AA:BB:CC:DD:EE:02"),
        (3, "AA:BB:CC:DD:EE:03"),
        (4, "AA:BB:CC:DD:EE:04"),
    ]
    for zid, ap in aps:
        observation = {a: (-40 if a == ap else -85) for _, a in aps}
        result = clf.classify(RSSIVector(observation))
        assert result.zone_id == zid, (
            f"CoO ошибся: ожидали {zid}, получили {result.zone_id} (сильнейший {ap})"
        )


def test_coo_unknown_aps_fallback_does_not_raise() -> None:
    """observation с полностью незнакомыми AP — fallback, не TrainingError."""
    fps, zone_types = _synthetic_calibration()
    clf = CellOfOriginClassifier()
    clf.train(fps, zone_types)

    result = clf.classify(
        RSSIVector({"00:11:22:33:44:55": -50, "FF:FF:FF:FF:FF:FF": -60})
    )
    # Ожидаем штатный ответ (не raise), но confidence 0.
    assert float(result.confidence) == 0.0
    assert result.classifier_name == "cell_of_origin"


def test_coo_not_trained_raises() -> None:
    clf = CellOfOriginClassifier()
    with pytest.raises(TrainingError) as exc:
        clf.classify(RSSIVector({"AA:BB:CC:DD:EE:01": -50}))
    assert exc.value.code == "not_trained"


def test_coo_empty_calibration_raises() -> None:
    clf = CellOfOriginClassifier()
    with pytest.raises(TrainingError) as exc:
        clf.train([], {})
    assert exc.value.code == "empty_calibration_set"


# ─── Gaussian Bayesian ───────────────────────────────────────────────────────


def test_gaussian_train_and_classify() -> None:
    fps, zone_types = _synthetic_calibration()
    clf = GaussianBayesianClassifier()
    clf.train(fps, zone_types)

    result = clf.classify(
        RSSIVector(
            {
                "AA:BB:CC:DD:EE:01": -80,
                "AA:BB:CC:DD:EE:02": -42,
                "AA:BB:CC:DD:EE:03": -80,
                "AA:BB:CC:DD:EE:04": -80,
            }
        )
    )
    assert result.zone_id == 2
    assert result.classifier_name == "gaussian_bayesian"
    assert 0.0 <= float(result.confidence) <= 1.0


def test_gaussian_classifies_each_zone_correctly() -> None:
    fps, zone_types = _synthetic_calibration()
    clf = GaussianBayesianClassifier()
    clf.train(fps, zone_types)

    aps = [
        (1, "AA:BB:CC:DD:EE:01"),
        (2, "AA:BB:CC:DD:EE:02"),
        (3, "AA:BB:CC:DD:EE:03"),
        (4, "AA:BB:CC:DD:EE:04"),
    ]
    for zid, ap in aps:
        observation = {a: (-45 if a == ap else -80) for _, a in aps}
        result = clf.classify(RSSIVector(observation))
        assert result.zone_id == zid


def test_gaussian_not_trained_raises() -> None:
    clf = GaussianBayesianClassifier()
    with pytest.raises(TrainingError) as exc:
        clf.classify(RSSIVector({"AA:BB:CC:DD:EE:01": -50}))
    assert exc.value.code == "not_trained"


# ─── Registry ─────────────────────────────────────────────────────────────────


def test_registry_contains_all_4_methods() -> None:
    names = set(registry.all_names())
    expected = {"cell_of_origin", "wknn", "gaussian_bayesian", "random_forest"}
    assert names == expected


def test_registry_each_spec_has_distinct_family() -> None:
    families = {spec.family for spec in registry.all_specs()}
    expected = {
        "proximity",
        "fingerprinting_deterministic",
        "fingerprinting_probabilistic",
        "fingerprinting_ml",
    }
    assert families == expected


def test_registry_factory_creates_fresh_instance() -> None:
    a = registry.build("wknn")
    b = registry.build("wknn")
    assert a is not b
    assert not a.is_trained() and not b.is_trained()


def test_registry_unknown_classifier_raises() -> None:
    with pytest.raises(KeyError):
        registry.get_spec("nonexistent_method")

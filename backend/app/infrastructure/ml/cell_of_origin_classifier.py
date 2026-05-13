from __future__ import annotations

from collections import defaultdict

from app.core.logging import get_logger
from app.domain.positioning.classifiers import PositionClassifier, TrainingError
from app.domain.positioning.entities import ZoneClassification
from app.domain.positioning.value_objects import Confidence
from app.domain.radiomap.entities import Fingerprint
from app.domain.radiomap.value_objects import BSSID, RSSIVector
from app.domain.zones.entities import ZoneType

log = get_logger(__name__)


class CellOfOriginClassifier(PositionClassifier):
    """Proximity-классификатор по сильнейшему AP."""

    def __init__(self) -> None:
        self._ap_to_zone: dict[BSSID, int] | None = None
        self._ap_mean_rssi: dict[BSSID, float] = {}
        self._zone_types: dict[int, ZoneType] = {}

    def is_trained(self) -> bool:
        return self._ap_to_zone is not None

    def train(
        self,
        calibration_set: list[Fingerprint],
        zone_types: dict[int, ZoneType],
    ) -> None:
        log.info(
            "[ml.coo.train] start",
            calibration_size=len(calibration_set),
        )
        if not calibration_set:
            raise TrainingError(
                code="empty_calibration_set",
                message="Калибровочная выборка пуста — нечем обучать CoO",
            )

        # Аккумулируем RSSI по (bssid, zone_id).
        agg: dict[BSSID, dict[int, list[int]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for fp in calibration_set:
            if fp.zone_id is None:
                raise TrainingError(
                    code="invalid_calibration",
                    message=f"Калибровочный fingerprint id={fp.id} без zone_id",
                )
            for bssid, dbm in fp.rssi_vector.samples.items():
                agg[bssid][fp.zone_id].append(dbm)

        if not agg:
            raise TrainingError(
                code="empty_calibration_set",
                message="В калибровке нет AP-наблюдений",
            )

        # Для каждого AP — зона с максимальным средним RSSI.
        ap_to_zone: dict[BSSID, int] = {}
        ap_mean_rssi: dict[BSSID, float] = {}
        for bssid, zone_samples in agg.items():
            best_zone, best_rssi = max(
                ((z, sum(s) / len(s)) for z, s in zone_samples.items()),
                key=lambda zr: zr[1],
            )
            ap_to_zone[bssid] = best_zone
            ap_mean_rssi[bssid] = best_rssi

        unique_zones = set(ap_to_zone.values())
        missing_types = unique_zones - zone_types.keys()
        if missing_types:
            raise TrainingError(
                code="missing_zone_types",
                message=(
                    f"Не указан ZoneType для зон {sorted(missing_types)}. "
                    "Use case должен загрузить все зоны через ZoneRepository."
                ),
            )

        self._ap_to_zone = ap_to_zone
        self._ap_mean_rssi = ap_mean_rssi
        self._zone_types = zone_types
        log.info(
            "[ml.coo.train] done",
            n_aps=len(ap_to_zone),
            n_zones=len(unique_zones),
        )

    def classify(self, observation: RSSIVector) -> ZoneClassification:
        if not self.is_trained():
            raise TrainingError(
                code="not_trained",
                message="CellOfOriginClassifier не обучен",
            )
        assert self._ap_to_zone is not None

        # Сильнейший AP среди известных в observation.
        best_bssid: BSSID | None = None
        best_rssi = -1000
        for bssid, dbm in observation.samples.items():
            if bssid in self._ap_to_zone and dbm > best_rssi:
                best_rssi = dbm
                best_bssid = bssid

        if best_bssid is None:
            # Ни одного знакомого AP — fallback: predict первую зону по словарю.
            # Это нечестно по точности (всегда не угадает на новых locale'ях),
            # но и кидать ошибку нельзя — иначе валится evaluate.
            # В дипломе именно такая статистика и интересна.
            zone_id = next(iter(set(self._ap_to_zone.values())))
            zone_type = self._zone_types.get(zone_id)
            if zone_type is None:
                raise TrainingError(
                    code="missing_zone_types",
                    message=f"Нет ZoneType для fallback zone_id={zone_id}",
                )
            return ZoneClassification(
                zone_id=zone_id,
                zone_type=zone_type,
                confidence=Confidence(0.0),
                classifier_name="cell_of_origin",
            )

        zone_id = self._ap_to_zone[best_bssid]
        zone_type = self._zone_types.get(zone_id)
        if zone_type is None:
            raise TrainingError(
                code="missing_zone_types",
                message=f"Нет ZoneType для предсказанной зоны id={zone_id}",
            )

        # Эвристика confidence: чем сильнее RSSI, тем выше уверенность.
        # -30 dBm → 1.0, -90 dBm → 0.0, линейная нормализация.
        confidence_value = max(0.0, min(1.0, (best_rssi + 90.0) / 60.0))

        log.debug(
            "[ml.coo.classify] done",
            predicted_zone_id=zone_id,
            best_bssid=str(best_bssid),
            best_rssi=best_rssi,
        )
        return ZoneClassification(
            zone_id=zone_id,
            zone_type=zone_type,
            confidence=Confidence(confidence_value),
            classifier_name="cell_of_origin",
        )

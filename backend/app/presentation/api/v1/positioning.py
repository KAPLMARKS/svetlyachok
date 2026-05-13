from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status

from app.application.attendance.record_attendance import (
    RecordAttendanceCommand,
    RecordAttendanceUseCase,
)
from app.application.positioning.classify_location import (
    ClassifyLocationCommand,
    ClassifyLocationUseCase,
)
from app.application.positioning.evaluate_classifiers import (
    EvaluateClassifiersUseCase,
)
from app.application.positioning.predict_all_classifiers import (
    PredictAllClassifiersUseCase,
)
from app.core.logging import get_logger
from app.domain.employees.entities import Employee, Role
from app.domain.radiomap.value_objects import RSSIVector
from app.presentation.dependencies import (
    get_classify_location_use_case,
    get_current_user,
    get_evaluate_classifiers_use_case,
    get_predict_all_classifiers_use_case,
    get_record_attendance_use_case,
    require_role,
)
from app.presentation.schemas.positioning import (
    ClassifierPredictionDTO,
    ClassifyRequest,
    ClassifyResponse,
    EvaluateRequest,
    EvaluateResponse,
    MethodMetricsDTO,
    PredictAllRequest,
    PredictAllResponse,
)

log = get_logger(__name__)

router = APIRouter(prefix="/positioning", tags=["positioning"])


@router.post(
    "/classify",
    response_model=ClassifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Классифицировать позицию по RSSI-вектору",
    description=(
        "Принимает RSSI-вектор (BSSID → dBm), возвращает предсказанную "
        "зону и confidence. При первом запросе классификатор lazy-обучается "
        "на калибровочных данных. Если калибровка отсутствует или "
        "недостаточна — 503 classifier_not_ready. После успешной "
        "классификации автоматически создаётся/продлевается AttendanceLog "
        "(см. /api/v1/attendance)."
    ),
)
async def classify_location(
    payload: ClassifyRequest,
    current_user: Employee = Depends(get_current_user),
    use_case: ClassifyLocationUseCase = Depends(get_classify_location_use_case),
    record_attendance_use_case: RecordAttendanceUseCase = Depends(
        get_record_attendance_use_case
    ),
) -> ClassifyResponse:
    log.debug(
        "[positioning.endpoint.classify] start",
        employee_id=current_user.id,
        ap_count=len(payload.rssi_vector),
    )

    cmd = ClassifyLocationCommand(
        rssi_vector=RSSIVector(payload.rssi_vector),
        employee_id=current_user.id,
    )
    result = await use_case.execute(cmd)

    # Авто-создание/продление AttendanceLog. Падение здесь не должно
    # ломать ответ /classify — клиент всё равно ждёт зону. Логируем как
    # WARNING с traceback'ом, чтобы оператор увидел проблему.
    try:
        attendance_cmd = RecordAttendanceCommand(
            employee_id=current_user.id,
            zone_id=result.zone_id,
            zone_type=result.zone_type,
            now=datetime.now(tz=UTC),
        )
        attendance_log = await record_attendance_use_case.execute(attendance_cmd)
        log.info(
            "[positioning.endpoint.classify] attendance_recorded",
            employee_id=current_user.id,
            attendance_log_id=attendance_log.id,
            attendance_status=attendance_log.status.value,
        )
    except Exception:
        log.warning(
            "[positioning.endpoint.classify] attendance_record_failed",
            employee_id=current_user.id,
            zone_id=result.zone_id,
            exc_info=True,
        )

    return ClassifyResponse(
        zone_id=result.zone_id,
        zone_type=result.zone_type.value,
        confidence=float(result.confidence),
        classifier_name=result.classifier_name,
    )


# ─── Сравнение методов (admin-only) ──────────────────────────────────────────


@router.post(
    "/predict-all",
    response_model=PredictAllResponse,
    status_code=status.HTTP_200_OK,
    summary="Предсказать зону всеми методами одновременно",
    description=(
        "Принимает RSSI-вектор и возвращает предсказание от каждого "
        "зарегистрированного классификатора (Cell of Origin, WKNN, "
        "Gaussian Bayesian, Random Forest). Используется на admin-странице "
        "/comparison для side-by-side проверки. Не пишет attendance."
    ),
)
async def predict_all(
    payload: PredictAllRequest,
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    use_case: PredictAllClassifiersUseCase = Depends(
        get_predict_all_classifiers_use_case
    ),
) -> PredictAllResponse:
    log.info("[positioning.endpoint.predict_all] start")

    result = await use_case.execute(RSSIVector(payload.rssi_vector))

    return PredictAllResponse(
        predictions=[
            ClassifierPredictionDTO(
                name=p.name,
                display_name=p.display_name,
                family=p.family,
                family_label=p.family_label,
                zone_id=p.zone_id,
                zone_type=p.zone_type,
                confidence=p.confidence,
                error_code=p.error_code,
                error_message=p.error_message,
            )
            for p in result.predictions
        ],
        calibration_size=result.calibration_size,
        n_zones=result.n_zones,
    )


@router.post(
    "/evaluate",
    response_model=EvaluateResponse,
    status_code=status.HTTP_200_OK,
    summary="k-fold CV сравнительная оценка всех методов",
    description=(
        "Прогон Stratified k-fold cross-validation на текущей калибровочной "
        "выборке. Для каждого классификатора возвращает accuracy / "
        "precision / recall / F1 (macro), confusion matrix, среднее время "
        "обучения и инференса. Тяжёлый endpoint — может занимать секунды "
        "при большой выборке. Только для admin."
    ),
)
async def evaluate_classifiers(
    payload: EvaluateRequest,
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    use_case: EvaluateClassifiersUseCase = Depends(
        get_evaluate_classifiers_use_case
    ),
) -> EvaluateResponse:
    log.info("[positioning.endpoint.evaluate] start", k_folds=payload.k_folds)

    result = await use_case.execute(k_folds=payload.k_folds)

    return EvaluateResponse(
        methods=[
            MethodMetricsDTO(
                name=m.name,
                display_name=m.display_name,
                family=m.family,
                family_label=m.family_label,
                accuracy=m.accuracy,
                precision_macro=m.precision_macro,
                recall_macro=m.recall_macro,
                f1_macro=m.f1_macro,
                confusion_matrix=m.confusion_matrix,
                zone_id_order=m.zone_id_order,
                train_time_ms_avg=m.train_time_ms_avg,
                inference_time_ms_avg=m.inference_time_ms_avg,
                n_predictions=m.n_predictions,
                error_code=m.error_code,
                error_message=m.error_message,
            )
            for m in result.methods
        ],
        n_calibration_samples=result.n_calibration_samples,
        n_zones=result.n_zones,
        n_folds_used=result.n_folds_used,
        notes=result.notes,
    )

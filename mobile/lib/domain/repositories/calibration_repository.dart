library;

import '../../core/result.dart';
import '../models/calibration_point.dart';

abstract class CalibrationRepository {
  Future<Result<CalibrationPoint>> submit(int zoneId);
}

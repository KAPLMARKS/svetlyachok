library;

import 'package:dio/dio.dart';

import '../../core/constants.dart';
import '../../core/errors.dart';
import '../../core/logging.dart';
import '../../core/result.dart';
import '../../domain/models/wifi_network.dart';
import '../api/api_exceptions.dart';
import '../local/prefs.dart';
import '../wifi/wifi_scan_service.dart';

class WalkInfo {
  const WalkInfo({
    required this.id,
    required this.zoneId,
    required this.stepLengthM,
    required this.startedAt,
  });

  final int id;
  final int zoneId;
  final double stepLengthM;
  final DateTime startedAt;
}

class WalkPointInfo {
  const WalkPointInfo({
    required this.id,
    required this.walkId,
    required this.zoneId,
    required this.xRel,
    required this.yRel,
    required this.capturedAt,
  });

  final int id;
  final int walkId;
  final int zoneId;
  final double xRel;
  final double yRel;
  final DateTime capturedAt;
}

class WalkRepository {
  WalkRepository({
    required Dio dio,
    required WifiScanService wifiScan,
    required Prefs prefs,
  })  : _dio = dio,
        _wifi = wifiScan,
        _prefs = prefs;

  final Dio _dio;
  final WifiScanService _wifi;
  final Prefs _prefs;

  Future<Result<WalkInfo>> start({
    required int zoneId,
    required double stepLengthM,
  }) async {
    AppLogger.instance.i(
      '[walk.start] zone=$zoneId step=$stepLengthM',
    );
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '$kApiVersionPrefix/calibration/walks',
        data: <String, dynamic>{
          'zone_id': zoneId,
          'step_length_m': stepLengthM,
        },
      );
      final body = response.data;
      if (body == null) {
        return failure(ServerFailure.internal(detail: 'empty_response'));
      }
      return success(
        WalkInfo(
          id: body['id'] as int,
          zoneId: body['zone_id'] as int,
          stepLengthM: (body['step_length_m'] as num).toDouble(),
          startedAt: DateTime.parse(body['started_at'] as String).toUtc(),
        ),
      );
    } on DioException catch (e) {
      AppLogger.instance.w('[walk.start] failed: ${e.response?.statusCode}');
      if (e.response?.statusCode == 403) {
        return failure(AuthFailure.forbidden());
      }
      return failure(mapDioErrorToFailure(e));
    }
  }

  Future<Result<WalkPointInfo>> capturePoint({
    required int walkId,
    required double xRel,
    required double yRel,
  }) async {
    final scan = await _wifi.scanOnce();
    return scan.fold(
      failure,
      (List<WifiNetwork> networks) async {
        if (networks.isEmpty) {
          return failure(
            const ServerFailure(
              code: 'wifi_no_results',
              message: 'Сканер не нашёл точек доступа',
            ),
          );
        }
        final vector = <String, int>{};
        for (final n in networks) {
          final existing = vector[n.bssid];
          if (existing == null || n.rssi > existing) {
            vector[n.bssid] = n.rssi;
          }
        }
        final deviceId = await _prefs.getOrCreateDeviceId();
        try {
          final response = await _dio.post<Map<String, dynamic>>(
            '$kApiVersionPrefix/calibration/walks/$walkId/points',
            data: <String, dynamic>{
              'rssi_vector': vector,
              'x_rel': xRel,
              'y_rel': yRel,
              'captured_at': DateTime.now().toUtc().toIso8601String(),
              'device_id': deviceId,
            },
          );
          final body = response.data;
          if (body == null) {
            return failure(ServerFailure.internal(detail: 'empty_response'));
          }
          AppLogger.instance.i(
            '[walk.capture] walkId=$walkId, fpId=${body['id']}, '
            'x=$xRel, y=$yRel, networks=${vector.length}',
          );
          return success(
            WalkPointInfo(
              id: body['id'] as int,
              walkId: body['walk_id'] as int,
              zoneId: body['zone_id'] as int,
              xRel: (body['x_rel'] as num).toDouble(),
              yRel: (body['y_rel'] as num).toDouble(),
              capturedAt:
                  DateTime.parse(body['captured_at'] as String).toUtc(),
            ),
          );
        } on DioException catch (e) {
          AppLogger.instance.w(
            '[walk.capture] failed: ${e.response?.statusCode}',
          );
          if (e.response?.statusCode == 403) {
            return failure(AuthFailure.forbidden());
          }
          return failure(mapDioErrorToFailure(e));
        }
      },
    );
  }

  Future<Result<void>> finish(int walkId) async {
    try {
      await _dio.post<Map<String, dynamic>>(
        '$kApiVersionPrefix/calibration/walks/$walkId/finish',
      );
      AppLogger.instance.i('[walk.finish] done walkId=$walkId');
      return success(null);
    } on DioException catch (e) {
      AppLogger.instance.w('[walk.finish] failed: ${e.response?.statusCode}');
      if (e.response?.statusCode == 403) {
        return failure(AuthFailure.forbidden());
      }
      return failure(mapDioErrorToFailure(e));
    }
  }
}

library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/repositories/walk_repository.dart';
import '../../data/sensors/pdr_sensor_service.dart';
import '../auth/providers.dart';
import '../scanning/providers.dart';

final Provider<WalkRepository> walkRepositoryProvider = Provider<WalkRepository>(
  (Ref ref) => WalkRepository(
    dio: ref.watch(dioProvider).main,
    wifiScan: ref.watch(wifiScanServiceProvider),
    prefs: ref.watch(prefsProvider),
  ),
);

/// PDR-сервис делается per-screen (autoDispose), чтобы остановить сенсоры
/// при уходе с экрана и не есть батарею.
final AutoDisposeProvider<PdrSensorService> pdrSensorServiceProvider =
    Provider.autoDispose<PdrSensorService>((Ref ref) {
  final svc = PdrSensorService();
  ref.onDispose(svc.dispose);
  return svc;
});

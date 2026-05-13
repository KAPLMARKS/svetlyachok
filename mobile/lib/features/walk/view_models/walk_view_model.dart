library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors.dart';
import '../../../core/logging.dart';
import '../../../data/sensors/pdr_sensor_service.dart';
import '../providers.dart';

enum WalkPhase { idle, active, finished }

class WalkScreenState {
  const WalkScreenState({
    this.phase = WalkPhase.idle,
    this.walkId,
    this.position = PdrPosition.origin,
    this.attemptCount = 0,
    this.successCount = 0,
    this.isBusy = false,
    this.lastErrorCode,
    this.lastErrorMessage,
  });

  final WalkPhase phase;
  final int? walkId;
  final PdrPosition position;
  final int attemptCount;
  final int successCount;
  final bool isBusy;
  final String? lastErrorCode;
  final String? lastErrorMessage;

  WalkScreenState copyWith({
    WalkPhase? phase,
    int? walkId,
    PdrPosition? position,
    int? attemptCount,
    int? successCount,
    bool? isBusy,
    String? lastErrorCode,
    String? lastErrorMessage,
    bool clearError = false,
  }) {
    return WalkScreenState(
      phase: phase ?? this.phase,
      walkId: walkId ?? this.walkId,
      position: position ?? this.position,
      attemptCount: attemptCount ?? this.attemptCount,
      successCount: successCount ?? this.successCount,
      isBusy: isBusy ?? this.isBusy,
      lastErrorCode:
          clearError ? null : (lastErrorCode ?? this.lastErrorCode),
      lastErrorMessage:
          clearError ? null : (lastErrorMessage ?? this.lastErrorMessage),
    );
  }
}

class WalkViewModel extends AutoDisposeFamilyNotifier<WalkScreenState, int> {
  StreamSubscription<PdrPosition>? _posSub;

  @override
  WalkScreenState build(int zoneId) {
    ref.onDispose(() {
      _posSub?.cancel();
    });
    return const WalkScreenState();
  }

  /// Запустить walk: POST /walks → подписка на PDR-стрим.
  Future<void> start({double stepLengthM = 0.7}) async {
    if (state.phase != WalkPhase.idle || state.isBusy) return;
    state = state.copyWith(isBusy: true, clearError: true);
    AppLogger.instance.i('[walk_vm.start] zone=$arg, step=$stepLengthM');

    final repo = ref.read(walkRepositoryProvider);
    final result = await repo.start(zoneId: arg, stepLengthM: stepLengthM);
    await result.fold(
      (Failure f) async {
        AppLogger.instance.w('[walk_vm.start] failed: ${f.code}');
        state = state.copyWith(
          isBusy: false,
          lastErrorCode: f.code,
          lastErrorMessage: f.message,
        );
      },
      (walk) async {
        final pdr = ref.read(pdrSensorServiceProvider);
        await pdr.start();
        _posSub = pdr.stream.listen((PdrPosition pos) {
          state = state.copyWith(position: pos);
        });
        state = state.copyWith(
          phase: WalkPhase.active,
          walkId: walk.id,
          isBusy: false,
          clearError: true,
        );
        AppLogger.instance.i('[walk_vm.start] active walk_id=${walk.id}');
      },
    );
  }

  /// Снять fingerprint в текущей PDR-точке.
  Future<void> capturePoint() async {
    if (state.phase != WalkPhase.active || state.isBusy || state.walkId == null) {
      return;
    }
    state = state.copyWith(
      isBusy: true,
      attemptCount: state.attemptCount + 1,
      clearError: true,
    );
    final pos = state.position;
    AppLogger.instance.i(
      '[walk_vm.capture] walk_id=${state.walkId}, '
      'x=${pos.xMeters.toStringAsFixed(2)}, y=${pos.yMeters.toStringAsFixed(2)}',
    );

    final repo = ref.read(walkRepositoryProvider);
    final result = await repo.capturePoint(
      walkId: state.walkId!,
      xRel: pos.xMeters,
      yRel: pos.yMeters,
    );
    result.fold(
      (Failure f) {
        AppLogger.instance.w('[walk_vm.capture] failed: ${f.code}');
        state = state.copyWith(
          isBusy: false,
          lastErrorCode: f.code,
          lastErrorMessage: f.message,
        );
      },
      (point) {
        AppLogger.instance.i('[walk_vm.capture] success id=${point.id}');
        state = state.copyWith(
          isBusy: false,
          successCount: state.successCount + 1,
          clearError: true,
        );
      },
    );
  }

  /// Закрыть walk + остановить сенсоры.
  Future<void> finish() async {
    if (state.phase != WalkPhase.active || state.walkId == null) return;
    state = state.copyWith(isBusy: true, clearError: true);

    await _posSub?.cancel();
    _posSub = null;
    final pdr = ref.read(pdrSensorServiceProvider);
    await pdr.stop();

    final repo = ref.read(walkRepositoryProvider);
    final result = await repo.finish(state.walkId!);
    result.fold(
      (Failure f) {
        AppLogger.instance.w('[walk_vm.finish] failed: ${f.code}');
        state = state.copyWith(
          isBusy: false,
          lastErrorCode: f.code,
          lastErrorMessage: f.message,
        );
      },
      (_) {
        AppLogger.instance.i('[walk_vm.finish] done walk_id=${state.walkId}');
        state = state.copyWith(
          phase: WalkPhase.finished,
          isBusy: false,
          clearError: true,
        );
      },
    );
  }
}

final AutoDisposeNotifierProviderFamily<WalkViewModel, WalkScreenState, int>
    walkProvider =
    AutoDisposeNotifierProvider.family<WalkViewModel, WalkScreenState, int>(
  WalkViewModel.new,
);

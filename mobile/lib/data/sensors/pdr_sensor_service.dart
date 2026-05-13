library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter_compass/flutter_compass.dart';
import 'package:pedometer/pedometer.dart';

import '../../core/logging.dart';

/// Snapshot позиции walk'а в локальной системе.
class PdrPosition {
  const PdrPosition({
    required this.xMeters,
    required this.yMeters,
    required this.headingDegrees,
    required this.stepsTaken,
  });

  /// +x = магнитный восток, метры от точки старта.
  final double xMeters;

  /// +y = магнитный север, метры.
  final double yMeters;

  /// Текущий heading [0, 360): 0 = север, 90 = восток.
  final double headingDegrees;

  /// Сколько шагов засчитано с момента start().
  final int stepsTaken;

  PdrPosition copyWith({
    double? xMeters,
    double? yMeters,
    double? headingDegrees,
    int? stepsTaken,
  }) =>
      PdrPosition(
        xMeters: xMeters ?? this.xMeters,
        yMeters: yMeters ?? this.yMeters,
        headingDegrees: headingDegrees ?? this.headingDegrees,
        stepsTaken: stepsTaken ?? this.stepsTaken,
      );

  static const PdrPosition origin = PdrPosition(
    xMeters: 0.0,
    yMeters: 0.0,
    headingDegrees: 0.0,
    stepsTaken: 0,
  );
}

class PdrSensorService {
  PdrSensorService({this.stepLengthMeters = 0.7});

  /// Длина шага в метрах. Реалистично 0.5-1.0; настраивается на старте walk'а.
  final double stepLengthMeters;

  StreamSubscription<StepCount>? _stepSub;
  StreamSubscription<CompassEvent>? _compassSub;

  /// Нужен, чтобы переводить абсолютные показания step counter
  /// (он считает шаги с момента загрузки телефона) в относительные.
  int? _stepBaseline;
  int _lastSteps = 0;
  double _lastHeading = 0.0;
  PdrPosition _position = PdrPosition.origin;

  final StreamController<PdrPosition> _controller =
      StreamController<PdrPosition>.broadcast();

  Stream<PdrPosition> get stream => _controller.stream;
  PdrPosition get current => _position;

  Future<void> start() async {
    AppLogger.instance.i(
      '[pdr.start] step_length_m=$stepLengthMeters',
    );
    _stepBaseline = null;
    _lastSteps = 0;
    _lastHeading = 0.0;
    _position = PdrPosition.origin;
    _controller.add(_position);

    // Compass: heading в градусах. flutter_compass уже использует
    // Android Sensor.TYPE_ROTATION_VECTOR (sensor fusion), точнее
    // raw-магнитометра.
    _compassSub = FlutterCompass.events?.listen(
      (event) {
        final h = event.heading;
        if (h == null) return;
        // Нормализуем в [0, 360).
        _lastHeading = (h % 360.0 + 360.0) % 360.0;
        _position = _position.copyWith(headingDegrees: _lastHeading);
        _controller.add(_position);
      },
      onError: (Object e, StackTrace st) {
        AppLogger.instance.e(
          '[pdr.compass] error: $e',
          error: e,
          stackTrace: st,
        );
      },
    );

    // Pedometer: stepCountStream возвращает абсолютный counter (с момента
    // boot'а телефона). Нужно высчитать дельты от первого события.
    _stepSub = Pedometer.stepCountStream.listen(
      (event) {
        final absoluteSteps = event.steps;
        _stepBaseline ??= absoluteSteps;
        final delta = absoluteSteps - _stepBaseline! - _lastSteps;
        if (delta <= 0) return;

        final headingRad = _lastHeading * math.pi / 180.0;
        final dx = stepLengthMeters * math.sin(headingRad) * delta;
        final dy = stepLengthMeters * math.cos(headingRad) * delta;
        _lastSteps += delta;
        _position = _position.copyWith(
          xMeters: _position.xMeters + dx,
          yMeters: _position.yMeters + dy,
          stepsTaken: _lastSteps,
        );
        _controller.add(_position);
        AppLogger.instance.d(
          '[pdr.step] steps=$_lastSteps, '
          'x=${_position.xMeters.toStringAsFixed(2)}, '
          'y=${_position.yMeters.toStringAsFixed(2)}, '
          'h=${_lastHeading.toStringAsFixed(0)}°',
        );
      },
      onError: (Object e, StackTrace st) {
        AppLogger.instance.e(
          '[pdr.pedometer] error: $e',
          error: e,
          stackTrace: st,
        );
      },
    );
  }

  Future<void> stop() async {
    AppLogger.instance.i('[pdr.stop] final_steps=$_lastSteps');
    await _stepSub?.cancel();
    await _compassSub?.cancel();
    _stepSub = null;
    _compassSub = null;
  }

  Future<void> dispose() async {
    await stop();
    await _controller.close();
  }
}

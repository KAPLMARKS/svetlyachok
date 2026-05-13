library;

import 'package:flutter/foundation.dart';
import 'package:logger/logger.dart';

/// Глобальная фабрика логгеров: один настроенный экземпляр + helper для
/// именованных под-логгеров (через тэги).
class AppLogger {
  AppLogger._();

  /// Уровень в зависимости от сборки. Foreground UI debug-сессии хотят
  /// видеть всё; release-сборка — только warning+.
  static Level _defaultLevel() => kDebugMode ? Level.trace : Level.warning;

  static Logger? _instance;

  /// Глобальный синглтон. Создаётся лениво при первом обращении.
  static Logger get instance {
    _instance ??= Logger(
      level: _defaultLevel(),
      printer: PrettyPrinter(
        methodCount: 0,
        errorMethodCount: 5,
        lineLength: 100,
        colors: kDebugMode,
        printEmojis: false,
        dateTimeFormat: DateTimeFormat.onlyTimeAndSinceStart,
      ),
    );
    return _instance!;
  }

  /// Сбрасывает синглтон (для тестов).
  @visibleForTesting
  static void reset() {
    _instance = null;
  }
}

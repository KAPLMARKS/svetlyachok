class Env {
  const Env._();

  /// Базовый URL backend без `/api/v1` (префикс добавляется в Dio).
  static const String backendUrl = String.fromEnvironment(
    'BACKEND_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  /// Включить расширенное логирование Dio (тело запросов/ответов).
  /// По умолчанию `false`, не используется в release-сборке.
  static const bool verboseHttpLogs = bool.fromEnvironment(
    'VERBOSE_HTTP',
    defaultValue: false,
  );
}

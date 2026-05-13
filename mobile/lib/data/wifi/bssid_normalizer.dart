library;

import '../../core/logging.dart';

final RegExp _hexOnly = RegExp(r'^[0-9A-Fa-f]+$');

String normalizeBssid(String raw) {
  final cleaned = raw.replaceAll(':', '').replaceAll('-', '');
  if (cleaned.length != 12 || !_hexOnly.hasMatch(cleaned)) {
    AppLogger.instance.w('[bssid] cannot normalize: $raw');
    throw FormatException('Invalid BSSID', raw);
  }
  final upper = cleaned.toUpperCase();
  return <String>[
    upper.substring(0, 2),
    upper.substring(2, 4),
    upper.substring(4, 6),
    upper.substring(6, 8),
    upper.substring(8, 10),
    upper.substring(10, 12),
  ].join(':');
}

library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'zone.freezed.dart';

@freezed
class Zone with _$Zone {
  const factory Zone({
    required int id,
    required String name,
    required String type,
    String? description,
    String? displayColor,
  }) = _Zone;
}

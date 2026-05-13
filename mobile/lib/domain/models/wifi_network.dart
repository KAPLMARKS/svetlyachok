library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'wifi_network.freezed.dart';

@freezed
class WifiNetwork with _$WifiNetwork {
  const factory WifiNetwork({
    required String bssid,
    required int rssi,
    String? ssid,
    int? frequency,
    String? capabilities,
  }) = _WifiNetwork;
}

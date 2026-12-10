import 'package:shared_preferences/shared_preferences.dart';

import '../models/game_mapping.dart';

class MobileSettings {
  final String serverUrl;
  final String apiKey;
  final String deviceId;
  final List<GameMapping> games;

  const MobileSettings({
    required this.serverUrl,
    required this.apiKey,
    required this.deviceId,
    required this.games,
  });

  bool get isConfigured => serverUrl.isNotEmpty && apiKey.isNotEmpty;
}

class SettingsService {
  static const _kServerUrl = 'server_url';
  static const _kApiKey = 'api_key';
  static const _kDeviceId = 'device_id';
  static const _kGames = 'games_json';

  static const List<GameMapping> _defaultGames = [
    GameMapping(
      gameId: 'pokemon_platinum',
      name: 'Pokemon Platinum (MelonDS)',
      platform: 'nds',
    ),
    GameMapping(
      gameId: 'zelda_oot3d',
      name: 'Zelda Ocarina of Time 3D (Azahar)',
      platform: '3ds',
    ),
    GameMapping(
      gameId: 'metroid_fusion',
      name: 'Metroid Fusion (RetroArch)',
      platform: 'gba',
    ),
  ];

  Future<MobileSettings> load() async {
    final prefs = await SharedPreferences.getInstance();
    final gamesRaw = prefs.getString(_kGames);
    return MobileSettings(
      serverUrl: prefs.getString(_kServerUrl) ?? 'http://192.168.1.100:8000',
      apiKey: prefs.getString(_kApiKey) ?? '',
      deviceId: prefs.getString(_kDeviceId) ?? 'android-phone',
      games: gamesRaw != null ? GameMapping.decodeList(gamesRaw) : _defaultGames,
    );
  }

  Future<void> save(MobileSettings settings) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kServerUrl, settings.serverUrl.trim());
    await prefs.setString(_kApiKey, settings.apiKey.trim());
    await prefs.setString(_kDeviceId, settings.deviceId.trim());
    await prefs.setString(_kGames, GameMapping.encodeList(settings.games));
  }
}

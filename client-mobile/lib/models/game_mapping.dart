import 'dart:convert';

class GameMapping {
  final String gameId;
  final String name;
  final String platform;
  final String? safTreeUri;
  final String? folderDisplayName;

  const GameMapping({
    required this.gameId,
    required this.name,
    required this.platform,
    this.safTreeUri,
    this.folderDisplayName,
  });

  GameMapping copyWith({
    String? gameId,
    String? name,
    String? platform,
    String? safTreeUri,
    String? folderDisplayName,
  }) {
    return GameMapping(
      gameId: gameId ?? this.gameId,
      name: name ?? this.name,
      platform: platform ?? this.platform,
      safTreeUri: safTreeUri ?? this.safTreeUri,
      folderDisplayName: folderDisplayName ?? this.folderDisplayName,
    );
  }

  Map<String, dynamic> toJson() => {
        'game_id': gameId,
        'name': name,
        'platform': platform,
        'saf_tree_uri': safTreeUri,
        'folder_display_name': folderDisplayName,
      };

  factory GameMapping.fromJson(Map<String, dynamic> json) => GameMapping(
        gameId: json['game_id'] as String,
        name: (json['name'] as String?) ?? (json['game_id'] as String),
        platform: (json['platform'] as String?) ?? 'nds',
        safTreeUri: json['saf_tree_uri'] as String?,
        folderDisplayName: json['folder_display_name'] as String?,
      );

  static String encodeList(List<GameMapping> items) =>
      jsonEncode(items.map((e) => e.toJson()).toList());

  static List<GameMapping> decodeList(String raw) {
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded
        .map((e) => GameMapping.fromJson(e as Map<String, dynamic>))
        .toList();
  }
}

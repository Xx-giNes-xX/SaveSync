enum CloudSyncState {
  unknown,
  inSync,
  downloadAvailable,
  uploadRecommended,
  notOnServer,
  conflict,
  error,
}

class SaveStatusResult {
  final String gameId;
  final bool existsOnServer;
  final CloudSyncState syncState;
  final bool cloudNewer;
  final String? serverTimestamp;
  final String? serverSha256;
  final String? errorMessage;

  const SaveStatusResult({
    required this.gameId,
    required this.existsOnServer,
    required this.syncState,
    required this.cloudNewer,
    this.serverTimestamp,
    this.serverSha256,
    this.errorMessage,
  });

  factory SaveStatusResult.fromJson(Map<String, dynamic> json) {
    final meta = json['server_metadata'] as Map<String, dynamic>?;
    return SaveStatusResult(
      gameId: json['game_id'] as String,
      existsOnServer: (json['exists_on_server'] as bool?) ?? false,
      syncState: _parseState(json['sync_state'] as String?),
      cloudNewer: (json['cloud_newer'] as bool?) ?? false,
      serverTimestamp: meta?['timestamp'] as String?,
      serverSha256: meta?['sha256_hash'] as String?,
    );
  }

  static CloudSyncState _parseState(String? raw) {
    switch (raw) {
      case 'IN_SYNC':
        return CloudSyncState.inSync;
      case 'DOWNLOAD_AVAILABLE':
        return CloudSyncState.downloadAvailable;
      case 'UPLOAD_RECOMMENDED':
        return CloudSyncState.uploadRecommended;
      case 'NOT_ON_SERVER':
        return CloudSyncState.notOnServer;
      case 'CONFLICT':
        return CloudSyncState.conflict;
      default:
        return CloudSyncState.unknown;
    }
  }
}

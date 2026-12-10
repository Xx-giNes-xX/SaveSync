import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;

import '../models/game_mapping.dart';
import '../models/save_metadata.dart';

class ApiService {
  final String serverUrl;
  final String apiKey;
  final String deviceId;

  const ApiService({
    required this.serverUrl,
    required this.apiKey,
    required this.deviceId,
  });

  String get _base => serverUrl.replaceAll(RegExp(r'/+$'), '');

  Map<String, String> get _authHeaders => {'X-API-Key': apiKey};

  Future<SaveStatusResult> getStatus(
    String gameId, {
    String? localHash,
    String? localTimestamp,
  }) async {
    final query = <String, String>{};
    if (localHash != null && localHash.isNotEmpty) query['local_hash'] = localHash;
    if (localTimestamp != null && localTimestamp.isNotEmpty) {
      query['local_timestamp'] = localTimestamp;
    }

    final uri = Uri.parse('$_base/api/v1/saves/$gameId/status')
        .replace(queryParameters: query.isEmpty ? null : query);
    final resp = await http.get(uri, headers: _authHeaders);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw Exception('HTTP ${resp.statusCode}: ${resp.body}');
    }
    return SaveStatusResult.fromJson(
      jsonDecode(resp.body) as Map<String, dynamic>,
    );
  }

  Future<void> uploadSave({
    required GameMapping game,
    required Uint8List zipBytes,
    required String sha256Hex,
    String? localTimestamp,
  }) async {
    final uri = Uri.parse('$_base/api/v1/saves/${game.gameId}');
    final request = http.MultipartRequest('POST', uri)
      ..headers.addAll(_authHeaders)
      ..fields['platform'] = game.platform
      ..fields['device_origin'] = deviceId
      ..fields['sha256_hash'] = sha256Hex;

    if (localTimestamp != null && localTimestamp.isNotEmpty) {
      request.fields['timestamp'] = localTimestamp;
    }

    request.files.add(
      http.MultipartFile.fromBytes(
        'file',
        zipBytes,
        filename: '${game.gameId}.zip',
      ),
    );

    final streamed = await request.send();
    final body = await streamed.stream.bytesToString();
    if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
      throw Exception('Upload HTTP ${streamed.statusCode}: $body');
    }
  }

  Future<Uint8List> downloadSave(String gameId) async {
    final uri = Uri.parse('$_base/api/v1/saves/$gameId');
    final resp = await http.get(uri, headers: _authHeaders);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw Exception('Download HTTP ${resp.statusCode}');
    }

    final expectedSha = resp.headers['x-save-sha256'];
    if (expectedSha != null && expectedSha.isNotEmpty) {
      final actualSha = sha256.convert(resp.bodyBytes).toString().toLowerCase();
      if (actualSha != expectedSha.trim().toLowerCase()) {
        throw Exception('SHA-256 inválido tras descarga ($actualSha != $expectedSha)');
      }
    }
    return resp.bodyBytes;
  }
}

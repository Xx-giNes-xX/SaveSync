import 'dart:typed_data';

import 'package:archive/archive.dart';
import 'package:crypto/crypto.dart';

import '../models/game_mapping.dart';
import '../models/save_metadata.dart';
import 'api_service.dart';
import 'saf_service.dart';

class SyncOrchestrator {
  final ApiService api;
  final SafService saf;

  const SyncOrchestrator({required this.api, required this.saf});

  Future<SaveStatusResult> checkStatus(GameMapping game) async {
    if (game.safTreeUri == null || game.safTreeUri!.isEmpty) {
      return SaveStatusResult(
        gameId: game.gameId,
        existsOnServer: false,
        syncState: CloudSyncState.unknown,
        cloudNewer: false,
        errorMessage: 'Selecciona una carpeta SAF primero',
      );
    }

    final localFiles = await saf.readTreeFiles(game.safTreeUri!);
    String? localHash;
    String? localTimestamp;

    if (localFiles.isNotEmpty) {
      final zipBytes = _encodeDeterministicZip(localFiles);
      localHash = sha256.convert(zipBytes).toString();
      final newestMs = localFiles
          .map((e) => e.lastModifiedMs)
          .reduce((a, b) => a > b ? a : b);
      if (newestMs > 0) {
        final dt = DateTime.fromMillisecondsSinceEpoch(newestMs, isUtc: true);
        localTimestamp = '${dt.toIso8601String().split('.').first}Z';
      }
    }

    return api.getStatus(
      game.gameId,
      localHash: localHash,
      localTimestamp: localTimestamp,
    );
  }

  Future<String> syncGame(GameMapping game) async {
    if (game.safTreeUri == null || game.safTreeUri!.isEmpty) {
      return 'Sin carpeta SAF asignada';
    }

    final status = await checkStatus(game);
    switch (status.syncState) {
      case CloudSyncState.inSync:
        return 'Sincronizado';
      case CloudSyncState.downloadAvailable:
        await _downloadAndApply(game);
        return 'Descargado desde la nube (+ backup .bak)';
      case CloudSyncState.uploadRecommended:
      case CloudSyncState.notOnServer:
        await _zipAndUpload(game);
        return 'Subido a la nube';
      case CloudSyncState.conflict:
        return 'Conflicto detectado (requiere resolución manual)';
      default:
        return status.errorMessage ?? 'Estado desconocido';
    }
  }

  Future<void> _zipAndUpload(GameMapping game) async {
    final files = await saf.readTreeFiles(game.safTreeUri!);
    if (files.isEmpty) {
      throw Exception('No hay archivos guardados en la carpeta seleccionada');
    }

    final zipBytes = _encodeDeterministicZip(files);
    final hash = sha256.convert(zipBytes).toString();
    final newestMs = files
        .map((e) => e.lastModifiedMs)
        .reduce((a, b) => a > b ? a : b);
    final dt = newestMs > 0
        ? DateTime.fromMillisecondsSinceEpoch(newestMs, isUtc: true)
        : DateTime.now().toUtc();
    final ts = '${dt.toIso8601String().split('.').first}Z';

    await api.uploadSave(
      game: game,
      zipBytes: zipBytes,
      sha256Hex: hash,
      localTimestamp: ts,
    );
  }

  Future<void> _downloadAndApply(GameMapping game) async {
    final zipBytes = await api.downloadSave(game.gameId);
    final archive = ZipDecoder().decodeBytes(zipBytes);

    final extracted = <SafFileEntry>[];
    for (final file in archive.files) {
      if (!file.isFile) continue;
      final name = file.name.replaceAll('\\', '/');
      if (name.startsWith('/') || name.contains('..')) {
        throw Exception('Ruta insegura en archivo zip: $name');
      }
      extracted.add(
        SafFileEntry(
          relativePath: name,
          bytes: Uint8List.fromList(file.content as List<int>),
          lastModifiedMs: 0,
        ),
      );
    }

    // Seguridad anti-pérdida: respaldo .bak en SAF antes de sobrescribir.
    await saf.backupTreeFiles(game.safTreeUri!);
    await saf.writeTreeFiles(game.safTreeUri!, extracted);
  }

  Uint8List _encodeDeterministicZip(List<SafFileEntry> files) {
    final sorted = [...files]..sort((a, b) => a.relativePath.compareTo(b.relativePath));
    final archive = Archive();
    for (final f in sorted) {
      final entry = ArchiveFile(f.relativePath, f.bytes.length, f.bytes)
        ..lastModTime = 0;
      archive.addFile(entry);
    }
    final encoded = ZipEncoder().encode(archive);
    return Uint8List.fromList(encoded ?? const []);
  }
}

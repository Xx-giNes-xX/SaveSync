import 'dart:typed_data';

import 'package:flutter/services.dart';

class SafPickedDirectory {
  final String uri;
  final String displayName;

  const SafPickedDirectory({required this.uri, required this.displayName});
}

class SafFileEntry {
  final String relativePath;
  final Uint8List bytes;
  final int lastModifiedMs;

  const SafFileEntry({
    required this.relativePath,
    required this.bytes,
    required this.lastModifiedMs,
  });
}

class SafService {
  static const MethodChannel _channel = MethodChannel('com.savesync.mobile/saf');

  Future<SafPickedDirectory?> pickDirectory() async {
    final res = await _channel.invokeMapMethod<String, dynamic>('pickDirectory');
    if (res == null) return null;
    return SafPickedDirectory(
      uri: res['uri'] as String,
      displayName: (res['displayName'] as String?) ?? 'Carpeta SAF',
    );
  }

  Future<List<SafFileEntry>> readTreeFiles(String treeUri) async {
    final rawList = await _channel.invokeListMethod<dynamic>(
      'readTreeFiles',
      {'treeUri': treeUri},
    );
    if (rawList == null) return [];
    return rawList.map((item) {
      final map = Map<String, dynamic>.from(item as Map);
      return SafFileEntry(
        relativePath: map['relativePath'] as String,
        bytes: map['bytes'] as Uint8List,
        lastModifiedMs: (map['lastModifiedMs'] as int?) ?? 0,
      );
    }).toList();
  }

  /// Creates a timestamped .bak snapshot inside `.savesync_backups/` via SAF before overwriting.
  Future<String?> backupTreeFiles(String treeUri) async {
    return _channel.invokeMethod<String>('backupTreeFiles', {'treeUri': treeUri});
  }

  Future<void> writeTreeFiles(String treeUri, List<SafFileEntry> files) async {
    await _channel.invokeMethod<bool>('writeTreeFiles', {
      'treeUri': treeUri,
      'files': files
          .map((f) => {
                'relativePath': f.relativePath,
                'bytes': f.bytes,
              })
          .toList(),
    });
  }
}

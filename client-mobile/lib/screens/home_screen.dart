import 'package:flutter/material.dart';

import '../models/game_mapping.dart';
import '../models/save_metadata.dart';
import '../services/api_service.dart';
import '../services/saf_service.dart';
import '../services/settings_service.dart';
import '../services/sync_orchestrator.dart';
import 'settings_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final SettingsService _settingsService = SettingsService();
  final SafService _saf = SafService();

  MobileSettings? _settings;
  final Map<String, SaveStatusResult> _statuses = {};
  final Map<String, String> _messages = {};
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final loaded = await _settingsService.load();
    setState(() => _settings = loaded);
    if (loaded.isConfigured) {
      await _refreshStatuses();
    }
  }

  SyncOrchestrator? _buildOrchestrator() {
    final s = _settings;
    if (s == null || !s.isConfigured) return null;
    return SyncOrchestrator(
      api: ApiService(
        serverUrl: s.serverUrl,
        apiKey: s.apiKey,
        deviceId: s.deviceId,
      ),
      saf: _saf,
    );
  }

  Future<void> _refreshStatuses() async {
    final orch = _buildOrchestrator();
    final settings = _settings;
    if (orch == null || settings == null) return;

    setState(() => _busy = true);
    try {
      for (final game in settings.games) {
        try {
          final status = await orch.checkStatus(game);
          _statuses[game.gameId] = status;
        } catch (e) {
          _statuses[game.gameId] = SaveStatusResult(
            gameId: game.gameId,
            existsOnServer: false,
            syncState: CloudSyncState.error,
            cloudNewer: false,
            errorMessage: e.toString(),
          );
        }
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _syncAll() async {
    final orch = _buildOrchestrator();
    final settings = _settings;
    if (orch == null || settings == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Configura primero la URL y API Key del servidor')),
      );
      return;
    }

    setState(() => _busy = true);
    try {
      for (final game in settings.games) {
        try {
          final msg = await orch.syncGame(game);
          _messages[game.gameId] = msg;
        } catch (e) {
          _messages[game.gameId] = 'Error: $e';
        }
      }
      await _refreshStatuses();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickFolder(int index) async {
    final settings = _settings;
    if (settings == null) return;

    final picked = await _saf.pickDirectory();
    if (picked == null) return;

    final updatedGames = [...settings.games];
    updatedGames[index] = updatedGames[index].copyWith(
      safTreeUri: picked.uri,
      folderDisplayName: picked.displayName,
    );
    final updated = MobileSettings(
      serverUrl: settings.serverUrl,
      apiKey: settings.apiKey,
      deviceId: settings.deviceId,
      games: updatedGames,
    );
    await _settingsService.save(updated);
    setState(() => _settings = updated);
    await _refreshStatuses();
  }

  Future<void> _openSettings() async {
    final settings = _settings;
    if (settings == null) return;

    final result = await Navigator.of(context).push<MobileSettings>(
      MaterialPageRoute(builder: (_) => SettingsScreen(initialSettings: settings)),
    );
    if (result != null) {
      await _settingsService.save(result);
      setState(() => _settings = result);
      await _refreshStatuses();
    }
  }

  Future<void> _addGameDialog() async {
    final settings = _settings;
    if (settings == null) return;

    final idCtrl = TextEditingController();
    final nameCtrl = TextEditingController();
    String platform = 'nds';

    final created = await showDialog<GameMapping>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Añadir Juego'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: idCtrl,
              decoration: const InputDecoration(labelText: 'game_id (ej. pokemon_emerald)'),
            ),
            TextField(
              controller: nameCtrl,
              decoration: const InputDecoration(labelText: 'Nombre visible'),
            ),
            DropdownButtonFormField<String>(
              value: platform,
              items: const [
                DropdownMenuItem(value: '3ds', child: Text('Nintendo 3DS (Azahar)')),
                DropdownMenuItem(value: 'nds', child: Text('Nintendo DS (MelonDS)')),
                DropdownMenuItem(value: 'gba', child: Text('GBA (RetroArch)')),
                DropdownMenuItem(value: 'snes', child: Text('SNES (RetroArch)')),
              ],
              onChanged: (v) => platform = v ?? 'nds',
              decoration: const InputDecoration(labelText: 'Plataforma'),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
          FilledButton(
            onPressed: () {
              if (idCtrl.text.trim().isEmpty) return;
              Navigator.pop(
                ctx,
                GameMapping(
                  gameId: idCtrl.text.trim(),
                  name: nameCtrl.text.trim().isEmpty ? idCtrl.text.trim() : nameCtrl.text.trim(),
                  platform: platform,
                ),
              );
            },
            child: const Text('Añadir'),
          ),
        ],
      ),
    );

    if (created != null) {
      final updated = MobileSettings(
        serverUrl: settings.serverUrl,
        apiKey: settings.apiKey,
        deviceId: settings.deviceId,
        games: [...settings.games, created],
      );
      await _settingsService.save(updated);
      setState(() => _settings = updated);
    }
  }

  Widget _statusChip(CloudSyncState state) {
    switch (state) {
      case CloudSyncState.inSync:
        return const Chip(
          label: Text('Sincronizado'),
          backgroundColor: Color(0xFF14532D),
          labelStyle: TextStyle(color: Colors.white),
        );
      case CloudSyncState.downloadAvailable:
        return const Chip(
          label: Text('Descargar'),
          backgroundColor: Color(0xFF92400E),
          labelStyle: TextStyle(color: Colors.white),
        );
      case CloudSyncState.uploadRecommended:
      case CloudSyncState.notOnServer:
        return const Chip(
          label: Text('Subir'),
          backgroundColor: Color(0xFF075985),
          labelStyle: TextStyle(color: Colors.white),
        );
      case CloudSyncState.conflict:
      case CloudSyncState.error:
        return const Chip(
          label: Text('Atención'),
          backgroundColor: Color(0xFF7F1D1D),
          labelStyle: TextStyle(color: Colors.white),
        );
      default:
        return const Chip(label: Text('Pendiente'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = _settings;
    return Scaffold(
      appBar: AppBar(
        title: const Text('SaveSync Mobile'),
        actions: [
          IconButton(
            onPressed: _busy ? null : _refreshStatuses,
            icon: const Icon(Icons.refresh),
            tooltip: 'Comprobar estado',
          ),
          IconButton(
            onPressed: _addGameDialog,
            icon: const Icon(Icons.add),
            tooltip: 'Añadir juego',
          ),
          IconButton(
            onPressed: _openSettings,
            icon: const Icon(Icons.settings),
            tooltip: 'Configuración',
          ),
        ],
      ),
      body: settings == null
          ? const Center(child: CircularProgressIndicator())
          : Column(
              children: [
                if (!settings.isConfigured)
                  MaterialBanner(
                    content: const Text('Configura la URL del servidor y tu API Key para comenzar.'),
                    actions: [
                      TextButton(onPressed: _openSettings, child: const Text('CONFIGURAR')),
                    ],
                  ),
                if (_busy) const LinearProgressIndicator(),
                Expanded(
                  child: ListView.separated(
                    padding: const EdgeInsets.all(12),
                    itemCount: settings.games.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 8),
                    itemBuilder: (context, idx) {
                      final game = settings.games[idx];
                      final st = _statuses[game.gameId];
                      final msg = _messages[game.gameId];
                      return Card(
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                children: [
                                  Expanded(
                                    child: Text(
                                      game.name,
                                      style: Theme.of(context).textTheme.titleMedium,
                                    ),
                                  ),
                                  _statusChip(st?.syncState ?? CloudSyncState.unknown),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Text(
                                'ID: ${game.gameId} • Plataforma: ${game.platform.toUpperCase()}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              const SizedBox(height: 8),
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      game.folderDisplayName != null
                                          ? 'Carpeta SAF: ${game.folderDisplayName}'
                                          : 'Sin carpeta SAF asignada',
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                  OutlinedButton.icon(
                                    onPressed: _busy ? null : () => _pickFolder(idx),
                                    icon: const Icon(Icons.folder_open),
                                    label: const Text('Carpeta'),
                                  ),
                                ],
                              ),
                              if (msg != null || st?.errorMessage != null)
                                Padding(
                                  padding: const EdgeInsets.only(top: 6),
                                  child: Text(
                                    msg ?? st!.errorMessage!,
                                    style: Theme.of(context).textTheme.bodySmall,
                                  ),
                                ),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: FilledButton.icon(
            onPressed: _busy ? null : _syncAll,
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
            icon: const Icon(Icons.cloud_sync),
            label: Text(_busy ? 'Sincronizando...' : 'Sincronizar Todo'),
          ),
        ),
      ),
    );
  }
}

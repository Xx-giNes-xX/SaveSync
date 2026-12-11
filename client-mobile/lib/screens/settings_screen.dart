import 'package:flutter/material.dart';

import '../services/settings_service.dart';

class SettingsScreen extends StatefulWidget {
  final MobileSettings initialSettings;

  const SettingsScreen({super.key, required this.initialSettings});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController _urlCtrl;
  late final TextEditingController _apiKeyCtrl;
  late final TextEditingController _deviceCtrl;

  @override
  void initState() {
    super.initState();
    _urlCtrl = TextEditingController(text: widget.initialSettings.serverUrl);
    _apiKeyCtrl = TextEditingController(text: widget.initialSettings.apiKey);
    _deviceCtrl = TextEditingController(text: widget.initialSettings.deviceId);
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _apiKeyCtrl.dispose();
    _deviceCtrl.dispose();
    super.dispose();
  }

  void _save() {
    final updated = MobileSettings(
      serverUrl: _urlCtrl.text.trim(),
      apiKey: _apiKeyCtrl.text.trim(),
      deviceId: _deviceCtrl.text.trim().isEmpty ? 'android-phone' : _deviceCtrl.text.trim(),
      games: widget.initialSettings.games,
    );
    Navigator.of(context).pop(updated);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Configuración del Servidor')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            controller: _urlCtrl,
            decoration: const InputDecoration(
              labelText: 'URL del Servidor SaveSync',
              hintText: 'https://savesync.tu-dominio.com',
              border: OutlineInputBorder(),
            ),
            keyboardType: TextInputType.url,
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _apiKeyCtrl,
            decoration: const InputDecoration(
              labelText: 'API Key (X-API-Key)',
              border: OutlineInputBorder(),
            ),
            obscureText: true,
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _deviceCtrl,
            decoration: const InputDecoration(
              labelText: 'Nombre del Dispositivo',
              hintText: 'android-pixel',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 24),
          FilledButton.icon(
            onPressed: _save,
            icon: const Icon(Icons.save),
            label: const Text('Guardar Configuración'),
          ),
        ],
      ),
    );
  }
}

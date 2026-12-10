# Cliente Móvil Android (SaveSync Flutter + SAF)

Aplicación Flutter para Android 11+ diseñada con soporte nativo para **Storage Access Framework (SAF)** mediante `MethodChannel` en Kotlin (`MainActivity.kt`), permitiendo leer y escribir carpetas de emuladores (**Azahar / Lime3DS**, **MelonDS**, **RetroArch**) sin requerir root.

## Características

- Selector de carpeta SAF persistente (`ACTION_OPEN_DOCUMENT_TREE` + `takePersistableUriPermission`).
- Configuración de `server_url`, `X-API-Key` y `device_id`.
- Empaquetado `.zip` en memoria, verificación SHA-256 en subida/descarga y **backup automático `.bak` en `.savesync_backups/`** antes de sobrescribir cualquier partida local.
- Botón principal **"Sincronizar Todo"** con indicadores visuales por juego.

## Ejecución

```bash
cd client-mobile
flutter pub get
flutter run
```

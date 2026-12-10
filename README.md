# SaveSync — Ecosistema Multiplataforma de Sincronización de Partidas Guardadas

**SaveSync** es un monorepo open-source diseñado para sincronizar partidas guardadas (*savegames*) de videojuegos retro y de Nintendo 3DS/2DS entre **Nintendo 3DS/2DS (Homebrew nativo)**, **PC (Windows / Linux / macOS)** y **Android (Storage Access Framework)** a través de una API REST ligera y autohospedable.

---

## Arquitectura del Ecosistema

```
┌─────────────────────────┐
│   Nintendo 3DS / 2DS    │  C++ / devkitPro (libctru, libcurl + mbedTLS, minizip)
│   (/3ds/SaveSync/)      │  Lee SD (Checkpoint / TWiLight++ / RetroArch), crea .bak
└────────────┬────────────┘
             │ HTTPS + X-API-Key
             ▼
┌─────────────────────────┐
│     Backend REST API    │  Python 3.12+ / FastAPI + SQLite + almacenamiento .zip
│   (Docker / Self-host)  │  Verifica SHA-256, anti Zip-Slip, backups rotativos
└───────▲─────────▲───────┘
        │         │
        │         └──────────────────────────┐
        │ HTTPS + X-API-Key                  │ HTTPS + X-API-Key
┌───────┴─────────────────┐       ┌──────────┴────────────────┐
│    Cliente Desktop      │       │     Cliente Android       │
│ Python (watchdog + CLI/ │       │ Flutter + Kotlin SAF      │
│ tray)                   │       │ (Android 11+ Scoped       │
│ Debounce 3s, auto-sync  │       │  Storage / Tree URIs)     │
└─────────────────────────┘       └───────────────────────────┘
```

---

## Estructura del Monorepo

```text
retro_savegame_sync_ecosystem/
├── README.md
├── .gitignore
├── backend/                          # API REST autohospedable (FastAPI + SQLite)
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── .env.example
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                   # Entrypoint FastAPI y lifespan
│   │   ├── config.py                 # Variables de entorno y rutas
│   │   ├── auth.py                   # Validación constante de X-API-Key
│   │   ├── database.py               # SQLite schema & CRUD de metadatos
│   │   ├── models.py                 # Esquemas Pydantic (SaveMetadata, SyncStatus)
│   │   ├── storage.py                # Verificación SHA-256, anti Zip-Slip, rotación .bak
│   │   └── routers/
│   │       ├── __init__.py
│   │       └── saves.py              # Endpoints /api/v1/saves*
│   └── tests/
│       ├── __init__.py
│       └── test_saves_api.py         # Suite de tests con pytest + TestClient
│
├── client-3ds/                       # Homebrew nativo Nintendo 3DS/2DS (C++17)
│   ├── Makefile                      # Compilación devkitARM -> .3dsx y .cia
│   ├── config.example.json           # Ejemplo para /3ds/SaveSync/config.json
│   ├── meta/
│   │   └── cia.rsf                   # Plantilla RSF para empaquetado .cia
│   ├── include/
│   │   ├── config.hpp                # Carga y validación de config.json
│   │   ├── network.hpp               # Cliente HTTPS libcurl + mbedTLS + X-API-Key
│   │   ├── zip_utils.hpp             # Compresión/extracción minizip + SHA-256 + .bak
│   │   └── sync_manager.hpp          # Orquestación de estado y sincronización
│   └── source/
│       ├── main.cpp                  # Bucle principal libctru (UI consola + A/X/Y)
│       ├── config.cpp
│       ├── network.cpp
│       ├── zip_utils.cpp
│       └── sync_manager.cpp
│
├── client-desktop/                   # Daemon / CLI multiplataforma (Python)
│   ├── config.example.json           # Mapeo game_id -> Azahar/RetroArch/MelonDS
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── savesync_desktop/
│   │   ├── __init__.py
│   │   ├── api_client.py             # Comunicación REST con X-API-Key
│   │   ├── archive.py                # Empaquetado .zip determinista, SHA-256 y .bak
│   │   ├── config.py                 # Carga de config.json y estado local
│   │   ├── sync_service.py           # Sync inicial + descarga/subida segura
│   │   ├── watcher.py                # Observador watchdog con debounce de 3s
│   │   ├── tray.py                   # Icono opcional en bandeja del sistema (pystray)
│   │   └── cli.py                    # Entrypoint CLI (watch / sync-now / status)
│   └── tests/
│       └── test_archive_and_sync.py
│
└── client-mobile/                    # App Android (Flutter + Kotlin SAF Bridge)
    ├── pubspec.yaml
    ├── lib/
    │   ├── main.dart
    │   ├── models/
    │   │   ├── game_mapping.dart     # Configuración por juego + SAF Tree URI
    │   │   └── save_metadata.dart    # Modelos API REST
    │   ├── services/
    │   │   ├── api_service.dart      # Cliente HTTP/Multipart con X-API-Key
    │   │   ├── saf_service.dart      # MethodChannel hacia Android SAF nativo
    │   │   ├── settings_service.dart # Persistencia SharedPreferences
    │   │   └── sync_orchestrator.dart# Lógica de sync + backup .bak en SAF
    │   └── screens/
    │       ├── home_screen.dart      # Lista de juegos + botón "Sincronizar Todo"
    │       └── settings_screen.dart  # URL servidor y API Key
    └── android/app/src/main/kotlin/com/savesync/mobile/
        └── MainActivity.kt           # Bridge SAF (ACTION_OPEN_DOCUMENT_TREE + R/W/Backup)
```

---

## Contrato de API y Seguridad de Datos

### Autenticación
Todas las rutas `/api/v1/*` requieren la cabecera HTTP:
```http
X-API-Key: <tu-clave-secreta>
```

### Endpoints Principales
| Método | Ruta | Descripción |
| :--- | :--- | :--- |
| `GET` | `/health` | Comprobación pública de salud del servicio. |
| `GET` | `/api/v1/saves` | Lista todas las partidas registradas y sus metadatos. |
| `GET` | `/api/v1/saves/{game_id}/status` | Compara `local_hash` y `local_timestamp` (UTC) contra la nube. |
| `POST` | `/api/v1/saves/{game_id}` | Recibe un `.zip` multipart, verifica integridad ZIP y SHA-256 y actualiza el registro. |
| `GET` | `/api/v1/saves/{game_id}` | Descarga el `.zip` más reciente con cabeceras `X-Save-SHA256` y `X-Save-Timestamp`. |

### Garantías Anti-Pérdida (`.bak`)
1. **Antes de sobrescribir archivos locales** en **3DS**, **Desktop** o **Android**, el cliente crea obligatoriamente una copia de seguridad `.bak` local.
2. **En el servidor**, antes de reemplazar `<game_id>.zip`, el backend rota el archivo anterior a `data/backups/<game_id>/` manteniendo las últimas versiones.
3. **Protección Zip-Slip**: El backend y todos los clientes rechazan entradas dentro del `.zip` que contengan `..` o rutas absolutas.

---

## Guía de Inicio Rápido

### 1. Backend (Docker)
```bash
cd backend
cp .env.example .env
# Edita SAVESYNC_API_KEY en .env
docker compose up -d --build
```
La API quedará disponible en `http://localhost:8000` (documentación OpenAPI en `/docs`).

Para ejecutar en local sin Docker:
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 2. Cliente Desktop
```bash
cd client-desktop
cp config.example.json config.json
# Configura server_url, api_key y tus rutas de Azahar / RetroArch / MelonDS
pip install -r requirements.txt
python -m savesync_desktop.cli watch
```

### 3. Cliente Nintendo 3DS
Requiere **devkitPro** con `devkitARM`, `libctru`, `3ds-curl`, `3ds-mbedtls`, `3ds-zlib`, `3ds-minizip` y `makerom`/`bannertool` (para `.cia`):
```bash
cd client-3ds
make          # Genera client-3ds.3dsx
make cia      # Genera client-3ds.cia (requiere makerom + bannertool)
```
Copia `config.example.json` a `sdmc:/3ds/SaveSync/config.json` en tu tarjeta SD y edita tu URL, `api_key` y rutas.

### 4. Cliente Android (Flutter)
```bash
cd client-mobile
flutter pub get
flutter run
```
En Android 11+, usa el selector de carpetas de cada juego para conceder acceso persistente **SAF** (`ACTION_OPEN_DOCUMENT_TREE`) a la carpeta de guardados de MelonDS, Azahar o RetroArch.

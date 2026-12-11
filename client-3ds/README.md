# Cliente Nintendo 3DS / 2DS (SaveSync Homebrew)

Cliente nativo en C++17 para Nintendo 3DS/2DS compilable como `.3dsx` (Homebrew Launcher) o `.cia`.

## Requisitos de Compilación (devkitPro)

Instala los paquetes mediante `dkp-pacman`:

```bash
dkp-pacman -S 3ds-dev 3ds-curl 3ds-mbedtls 3ds-zlib 3ds-minizip
```

Compilar `.3dsx`:

```bash
make
```

Compilar `.cia` (requiere `makerom` en `PATH`):

```bash
make cia
```

## Configuración en la Tarjeta SD

1. Copia `SaveSync.3dsx` a `sdmc:/3ds/SaveSync/SaveSync.3dsx`.
2. Copia `config.example.json` a `sdmc:/3ds/SaveSync/config.json` y edita:
   - `server_url` y `api_key`.
   - `games`: mapea cada `game_id` con su ruta en la SD (`Checkpoint` para juegos 3DS o `.sav`/`.srm` para TWiLight Menu++ / RetroArch).
3. Si usas HTTPS con certificados Let's Encrypt / propios, coloca tu CA bundle en `sdmc:/3ds/SaveSync/cacert.pem` (o ajusta `verify_tls: false` en redes LAN locales de confianza).

## Controles

- **D-Pad Arriba / Abajo**: Seleccionar juego.
- **A**: Sincronización inteligente (sube o descarga según el estado en la nube).
- **X**: Subida forzada a la nube.
- **Y**: Descarga forzada desde la nube (crea copia `.bak` antes de sobrescribir).
- **R**: Refrescar estado de todos los juegos.
- **START**: Salir al Homebrew Launcher / Menú HOME.

"""Command-line entrypoint for SaveSync Desktop."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

from savesync_desktop.api_client import SaveSyncApiClient
from savesync_desktop.config import DesktopConfig, LocalStateStore
from savesync_desktop.sync_service import SyncService
from savesync_desktop.tray import run_tray_icon
from savesync_desktop.watcher import start_watcher


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="savesync-desktop",
        description="SaveSync background sync daemon & CLI for PC emulators",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to config.json (default: ./config.json)",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path(".savesync_state.json"),
        help="Path to local state file (default: ./.savesync_state.json)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )

    sub = parser.add_subparsers(dest="command", required=False)
    watch_cmd = sub.add_parser("watch", help="Sync on startup and watch for save changes")
    watch_cmd.add_argument(
        "--tray",
        action="store_true",
        help="Show a system tray icon while watching",
    )
    sub.add_parser("sync-now", help="Run a one-shot startup/cloud sync and exit")
    sub.add_parser("status", help="Print sync status for all configured games")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "watch"

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if not args.config.exists():
        print(
            f"Config file not found: {args.config}. Copy config.example.json to config.json first.",
            file=sys.stderr,
        )
        return 1

    config = DesktopConfig.load(args.config)
    api = SaveSyncApiClient(config)
    state = LocalStateStore(args.state)
    service = SyncService(config=config, api=api, state=state)

    try:
        if command == "status":
            for game in config.games:
                info = api.get_status(game.game_id)
                print(f"{game.game_id:24s} [{game.platform:4s}] -> {info['sync_state']}")
            return 0

        if command == "sync-now":
            results = service.sync_on_startup()
            for gid, status in results.items():
                print(f"{gid}: {status}")
            return 0

        # watch mode
        startup_results = service.sync_on_startup()
        for gid, status in startup_results.items():
            logging.info("Startup %s -> %s", gid, status)

        observer, handler = start_watcher(service)
        stop_event = threading.Event()

        def request_stop(*_args) -> None:
            stop_event.set()

        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)

        use_tray = getattr(args, "tray", False)
        if use_tray:
            launched = run_tray_icon(
                on_sync_now=service.sync_on_startup,
                on_quit=request_stop,
            )
            if not launched:
                stop_event.wait()
        else:
            stop_event.wait()

        handler.cancel_all()
        observer.stop()
        observer.join(timeout=5.0)
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())

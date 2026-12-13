"""Command line entry point: ``python -m gestureos``."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections import Counter
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, load_config
from .i18n import Translator
from .logging_setup import setup_logging
from .paths import ModelError, user_data_dir

log = logging.getLogger("gestureos")


def _say(text: str) -> None:
    """Print on any console code page; a windowed build has no console at all."""
    if sys.stdout is None:
        return
    encoding = sys.stdout.encoding or "ascii"
    sys.stdout.write(text.encode(encoding, "replace").decode(encoding) + "\n")
    sys.stdout.flush()


def _fatal(text: str) -> int:
    """Report an error the user must see, even when there is no console."""
    log.error(text)
    if sys.stderr is None and sys.platform == "win32":
        import ctypes

        icon_error = 0x10
        ctypes.windll.user32.MessageBoxW(None, text, "GestureOS", icon_error)
    return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gestureos",
        description="Control your PC with hand gestures, behind a face login. "
                    "Run without option to start the application.")
    parser.add_argument("--check", action="store_true",
                        help="test camera, audio, brightness and model files, then exit")
    parser.add_argument("--video", type=Path, metavar="FILE",
                        help="demo mode: read gestures from a video; no real action is executed")
    parser.add_argument("--headless", action="store_true",
                        help="with --video: no window, print a summary")
    parser.add_argument("--max-seconds", type=float, metavar="S",
                        help="with --video: stop after S seconds of video")
    parser.add_argument("--camera", type=int, metavar="N", help="camera number (0 = first)")
    parser.add_argument("--delete-data", action="store_true",
                        help="permanently delete faces, PIN and access log, then exit")
    parser.add_argument("--yes", action="store_true", help="with --delete-data: do not ask")
    parser.add_argument("--verbose", action="store_true", help="detailed log")
    parser.add_argument("--version", action="version", version=f"GestureOS {__version__}")
    return parser


def _delete_data(data_dir: Path, confirmed: bool) -> int:
    from .storage.db import wipe

    if not confirmed:
        if sys.stdin is None or not sys.stdin.isatty():
            _say("Add --yes to confirm the permanent deletion.")
            return 2
        _say(f"Permanently delete all faces, the PIN and the access log in {data_dir}? [y/N]")
        if sys.stdin.readline().strip().lower() not in ("y", "yes", "o", "oui"):
            return 2
    try:
        removed = wipe(data_dir)
    except PermissionError:
        return _fatal("Close GestureOS before deleting its data.")
    _say(f"{len(removed)} file(s) deleted.")
    return 0


def _run_video(config: Config, path: Path, headless: bool, max_seconds: float | None) -> int:
    from .actions.dispatcher import ActionDispatcher
    from .actions.fallback import simulated_backends
    from .app import App
    from .camera import CameraError, VideoFile
    from .ui.window import CvWindow, HeadlessWindow

    try:
        source = VideoFile(path, realtime=not headless)
    except CameraError as exc:
        return _fatal(str(exc))
    window = HeadlessWindow() if headless else CvWindow()
    dispatcher = ActionDispatcher(simulated_backends(), config.brightness.minimum)
    dispatcher.start()
    dispatcher.flush()
    try:
        app = App(config, source, dispatcher, window, storage=None)
        wall, cpu = time.perf_counter(), time.process_time()
        app.run(max_seconds)
        wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
        dispatcher.flush()
        counts = Counter(c.action or c.kind for c in app.commands)
        _say(f"{app.frames} frames in {wall:.1f} s: {app.frames / max(wall, 1e-9):.1f} FPS, "
             f"CPU {100 * cpu / max(wall, 1e-9):.0f} % of one core")
        _say("Commands: " + (", ".join(f"{k} x{n}" for k, n in counts.items()) or "none"))
    finally:
        source.close()
        dispatcher.stop()
        window.destroy()
    return 0


def _run_live(config: Config, data_dir: Path) -> int:
    from .actions.base import create_backends
    from .actions.dispatcher import ActionDispatcher
    from .app import App
    from .camera import Camera
    from .storage.crypto import CryptoError
    from .storage.db import Storage
    from .storage.migrations import MigrationError
    from .ui.window import CvWindow

    try:
        storage = Storage(data_dir)
    except (CryptoError, MigrationError) as exc:
        return _fatal(f"{Translator(config.language)('data_unreadable')}\n\n{exc}")
    dispatcher = ActionDispatcher(create_backends(), config.brightness.minimum)
    camera = Camera(config.camera.index, config.camera.width, config.camera.height)
    window = CvWindow()
    try:
        app = App(config, camera, dispatcher, window, storage)
        dispatcher.start()
        app.run()
    except CryptoError as exc:
        return _fatal(f"{Translator(config.language)('data_unreadable')}\n\n{exc}")
    finally:
        camera.close()
        dispatcher.stop()
        window.destroy()
        storage.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.headless and not args.video:
        parser.error("--headless requires --video")
    data_dir = user_data_dir()
    setup_logging(data_dir, args.verbose)
    try:
        if args.check:
            from .diagnostics import run_checks

            return 0 if run_checks(data_dir, _say) else 1
        if args.delete_data:
            return _delete_data(data_dir, args.yes)
        config = load_config(data_dir / "config.toml")
        if args.camera is not None:
            from dataclasses import replace

            config = replace(config, camera=replace(config.camera, index=args.camera))
        if args.video:
            return _run_video(config, args.video, args.headless, args.max_seconds)
        return _run_live(config, data_dir)
    except KeyboardInterrupt:
        return 0
    except ConfigError as exc:
        return _fatal(f"Configuration: {exc}")
    except ModelError as exc:
        return _fatal(str(exc))
    except Exception as exc:  # last resort: log the traceback and tell the user where it is
        log.exception("unexpected error")
        return _fatal(f"Unexpected error: {exc}\nDetails: {data_dir / 'logs' / 'gestureos.log'}")


if __name__ == "__main__":
    sys.exit(main())

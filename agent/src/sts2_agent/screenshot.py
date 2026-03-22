from __future__ import annotations

import asyncio
import base64
import logging
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def _find_game_window_id() -> int | None:
    """Find the Slay the Spire 2 main window ID using CGWindowList."""
    try:
        import Quartz

        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly,
            Quartz.kCGNullWindowID,
        )
        best: tuple[int, int] | None = None  # (window_id, area)
        for w in windows:
            owner = w.get("kCGWindowOwnerName", "")
            if "Slay" not in owner and "Spire" not in owner:
                continue
            bounds = w.get("kCGWindowBounds", {})
            area = int(bounds.get("Width", 0)) * int(bounds.get("Height", 0))
            wid = int(w["kCGWindowNumber"])
            # Pick the largest window (the game, not the titlebar)
            if best is None or area > best[1]:
                best = (wid, area)

        if best:
            logger.info("Found game window ID: %d (area: %d)", best[0], best[1])
            return best[0]
    except ImportError:
        logger.warning("pyobjc-framework-Quartz not installed, cannot find game window")
    except Exception:
        logger.debug("Error finding game window", exc_info=True)

    return None


class ScreenshotCapture:
    """Periodically capture screenshots of the game window on macOS."""

    def __init__(self, fps: float = 3.0) -> None:
        self._interval = 1.0 / fps
        self._running = False
        self._window_id: int | None = None
        self._find_attempts = 0

    async def start(self, broadcast_fn) -> None:
        """Start capturing screenshots and broadcasting them."""
        self._running = True
        logger.info("Starting screenshot capture (%.1f fps)", 1.0 / self._interval)

        while self._running:
            try:
                b64 = await self._capture()
                if b64:
                    await broadcast_fn({
                        "type": "screenshot",
                        "image": b64,
                    })
            except Exception:
                logger.debug("Screenshot capture error", exc_info=True)

            await asyncio.sleep(self._interval)

    def stop(self) -> None:
        self._running = False

    async def _capture(self) -> str:
        """Capture a screenshot and return as base64 JPEG."""
        # Find game window if we don't have it yet
        if self._window_id is None and self._find_attempts < 30:
            self._find_attempts += 1
            self._window_id = _find_game_window_id()
            if self._window_id is None:
                return ""

        if self._window_id is None:
            return ""

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp_path = tmp.name

        # Capture the specific window by ID
        proc = await asyncio.create_subprocess_exec(
            "screencapture", "-x", "-t", "jpg",
            "-l", str(self._window_id),
            tmp_path,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

        path = Path(tmp_path)
        if not path.exists() or path.stat().st_size == 0:
            # Window might have been recreated, reset and retry
            self._window_id = None
            self._find_attempts = 0
            path.unlink(missing_ok=True)
            return ""

        data = path.read_bytes()
        path.unlink(missing_ok=True)

        return base64.b64encode(data).decode("ascii")

from __future__ import annotations

import asyncio
import base64
import io
import logging

logger = logging.getLogger(__name__)

try:
    import Quartz
    from CoreFoundation import CFDataGetBytes, CFDataGetLength, CFRelease
    HAS_QUARTZ = True
except ImportError:
    HAS_QUARTZ = False
    logger.warning("pyobjc-framework-Quartz not installed, screenshot capture disabled")


def _find_game_window_id() -> int | None:
    """Find the Slay the Spire 2 main window ID using CGWindowList."""
    if not HAS_QUARTZ:
        return None
    try:
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly,
            Quartz.kCGNullWindowID,
        )
        best: tuple[int, int] | None = None
        for w in windows:
            owner = w.get("kCGWindowOwnerName", "")
            if "Slay" not in owner and "Spire" not in owner:
                continue
            bounds = w.get("kCGWindowBounds", {})
            area = int(bounds.get("Width", 0)) * int(bounds.get("Height", 0))
            wid = int(w["kCGWindowNumber"])
            if best is None or area > best[1]:
                best = (wid, area)

        if best:
            logger.info("Found game window ID: %d (area: %d)", best[0], best[1])
            return best[0]
    except Exception:
        logger.debug("Error finding game window", exc_info=True)
    return None


def _capture_window(window_id: int, jpeg_quality: float = 0.5) -> bytes | None:
    """Capture a window directly via Quartz and return JPEG bytes."""
    if not HAS_QUARTZ:
        return None

    try:
        # Capture the window as a CGImage
        cg_image = Quartz.CGWindowListCreateImage(
            Quartz.CGRectNull,  # capture full window bounds
            Quartz.kCGWindowListOptionIncludingWindow,
            window_id,
            Quartz.kCGWindowImageBoundsIgnoreFraming,
        )
        if cg_image is None:
            return None

        # Convert to JPEG using NSBitmapImageRep
        from AppKit import NSBitmapImageRep, NSJPEGFileType

        bitmap = NSBitmapImageRep.alloc().initWithCGImage_(cg_image)
        jpeg_data = bitmap.representationUsingType_properties_(
            NSJPEGFileType, {
                "NSImageCompressionFactor": jpeg_quality,
            }
        )

        if jpeg_data is None:
            return None

        return bytes(jpeg_data)
    except Exception:
        logger.debug("Window capture error", exc_info=True)
        return None


class ScreenshotCapture:
    """Periodically capture screenshots of the game window on macOS."""

    def __init__(self, fps: float = 30.0, jpeg_quality: float = 0.5) -> None:
        self._interval = 1.0 / fps
        self._jpeg_quality = jpeg_quality
        self._running = False
        self._window_id: int | None = None
        self._find_attempts = 0

    async def start(self, broadcast_fn) -> None:
        """Start capturing screenshots and broadcasting them."""
        self._running = True
        logger.info("Starting screenshot capture (%.0f fps, quality=%.1f)", 1.0 / self._interval, self._jpeg_quality)

        while self._running:
            try:
                # Find game window if needed
                if self._window_id is None and self._find_attempts < 60:
                    self._find_attempts += 1
                    self._window_id = _find_game_window_id()
                    if self._window_id is None:
                        await asyncio.sleep(1)
                        continue

                if self._window_id is None:
                    await asyncio.sleep(1)
                    continue

                # Capture in thread pool to not block event loop
                loop = asyncio.get_running_loop()
                jpeg_bytes = await loop.run_in_executor(
                    None, _capture_window, self._window_id, self._jpeg_quality
                )

                if jpeg_bytes:
                    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
                    await broadcast_fn({
                        "type": "screenshot",
                        "image": b64,
                    })
                else:
                    # Window might have closed, reset
                    self._window_id = None
                    self._find_attempts = 0

            except Exception:
                logger.debug("Screenshot capture error", exc_info=True)

            await asyncio.sleep(self._interval)

    def stop(self) -> None:
        self._running = False

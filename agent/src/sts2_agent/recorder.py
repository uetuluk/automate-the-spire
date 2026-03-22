from __future__ import annotations

import logging
import re
import signal
import subprocess
import time
from datetime import datetime

from .config import Config

logger = logging.getLogger(__name__)


class Recorder:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._process: subprocess.Popen | None = None
        self._start_time: float = 0

    @property
    def is_recording(self) -> bool:
        if self._process is None:
            return False
        poll = self._process.poll()
        if poll is not None:
            # Process died — log stderr
            stderr = ""
            if self._process.stderr:
                try:
                    stderr = self._process.stderr.read().decode(errors="replace")
                except Exception:
                    pass
            if stderr:
                logger.error("FFmpeg exited with code %d:\n%s", poll, stderr[-500:])
            self._process = None
            self._start_time = 0
            return False
        return True

    @property
    def duration(self) -> float:
        if not self.is_recording:
            return 0.0
        return time.time() - self._start_time

    def detect_screens(self) -> list[tuple[str, str]]:
        """Detect available screen capture devices. Returns list of (index, name)."""
        result = subprocess.run(
            ["ffmpeg", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
            capture_output=True,
            text=True,
        )
        screens = []
        for line in result.stderr.splitlines():
            match = re.search(r"\[(\d+)\]\s+(Capture screen \d+)", line)
            if match:
                screens.append((match.group(1), match.group(2)))
        logger.info("Detected screens: %s", screens)
        return screens

    def start(
        self,
        screen1: str | None = None,
        screen2: str | None = None,
    ) -> None:
        """Start recording. Auto-detects screen indices if not provided."""
        if self.is_recording:
            logger.warning("Already recording")
            return

        # Auto-detect screens if not specified
        if screen1 is None or screen2 is None:
            screens = self.detect_screens()
            if len(screens) >= 2:
                screen1 = screen1 or screens[0][0]
                screen2 = screen2 or screens[1][0]
            elif len(screens) == 1:
                # Single screen — record just that one
                screen1 = screen1 or screens[0][0]
                screen2 = None
                logger.info("Only 1 screen detected, recording single screen")
            else:
                logger.error("No screen capture devices found")
                return

        self._config.recordings_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        output_path = self._config.recordings_dir / f"{timestamp}.mp4"
        fps = str(self._config.recording_fps)

        if screen2:
            # Two screens side-by-side
            cmd = [
                "ffmpeg",
                "-y",
                "-f", "avfoundation",
                "-framerate", fps,
                "-capture_cursor", "1",
                "-i", f"{screen1}:none",
                "-f", "avfoundation",
                "-framerate", fps,
                "-capture_cursor", "1",
                "-i", f"{screen2}:none",
                "-filter_complex",
                "[0:v]scale=1920:1080[left];[1:v]scale=1920:1080[right];[left][right]hstack=inputs=2",
                "-c:v", "h264_videotoolbox",
                "-b:v", "5M",
                "-r", fps,
                str(output_path),
            ]
        else:
            # Single screen
            cmd = [
                "ffmpeg",
                "-y",
                "-f", "avfoundation",
                "-framerate", fps,
                "-capture_cursor", "1",
                "-i", f"{screen1}:none",
                "-c:v", "h264_videotoolbox",
                "-b:v", "5M",
                "-r", fps,
                str(output_path),
            ]

        logger.info("Starting recording: %s", output_path)
        logger.info("FFmpeg command: %s", " ".join(cmd))

        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._start_time = time.time()

        # Check if it started OK (give it a moment)
        time.sleep(0.5)
        if self._process.poll() is not None:
            stderr = self._process.stderr.read().decode(errors="replace") if self._process.stderr else ""
            logger.error("FFmpeg failed to start:\n%s", stderr[-500:])
            self._process = None
            self._start_time = 0

    def stop(self) -> None:
        """Stop recording gracefully."""
        if not self._process or self._process.poll() is not None:
            self._process = None
            self._start_time = 0
            return

        logger.info("Stopping recording (duration: %.1fs)", self.duration)
        # Send 'q' to ffmpeg stdin for graceful stop
        try:
            if self._process.stdin:
                self._process.stdin.write(b"q")
                self._process.stdin.flush()
        except (BrokenPipeError, OSError):
            pass

        try:
            self._process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            logger.warning("FFmpeg didn't stop gracefully, sending SIGINT")
            self._process.send_signal(signal.SIGINT)
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()

        rc = self._process.returncode
        if rc and rc != 0:
            stderr = ""
            if self._process.stderr:
                try:
                    stderr = self._process.stderr.read().decode(errors="replace")
                except Exception:
                    pass
            logger.warning("FFmpeg exited with code %d: %s", rc, stderr[-200:])
        else:
            logger.info("Recording saved successfully")

        self._process = None
        self._start_time = 0

from __future__ import annotations

import logging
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
        return self._process is not None and self._process.poll() is None

    @property
    def duration(self) -> float:
        if not self.is_recording:
            return 0.0
        return time.time() - self._start_time

    def list_devices(self) -> str:
        """List available avfoundation capture devices."""
        result = subprocess.run(
            [
                "ffmpeg",
                "-f", "avfoundation",
                "-list_devices", "true",
                "-i", "",
            ],
            capture_output=True,
            text=True,
        )
        # ffmpeg prints device list to stderr
        return result.stderr

    def start(
        self,
        screen1: str = "1",
        screen2: str = "2",
    ) -> None:
        """Start recording two screens side-by-side."""
        if self.is_recording:
            logger.warning("Already recording")
            return

        self._config.recordings_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        output_path = self._config.recordings_dir / f"{timestamp}.mp4"
        fps = str(self._config.recording_fps)

        cmd = [
            "ffmpeg",
            "-y",
            # Input 1: game screen
            "-f", "avfoundation",
            "-framerate", fps,
            "-capture_cursor", "1",
            "-i", f"{screen1}:none",
            # Input 2: UI screen
            "-f", "avfoundation",
            "-framerate", fps,
            "-capture_cursor", "1",
            "-i", f"{screen2}:none",
            # Side-by-side filter
            "-filter_complex",
            "[0:v]scale=1920:1080[left];[1:v]scale=1920:1080[right];[left][right]hstack=inputs=2",
            # HW-accelerated encoding
            "-c:v", "h264_videotoolbox",
            "-b:v", "5M",
            "-r", fps,
            str(output_path),
        ]

        logger.info("Starting recording: %s", output_path)
        logger.debug("FFmpeg command: %s", " ".join(cmd))

        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._start_time = time.time()

    def stop(self) -> None:
        """Stop recording gracefully."""
        if not self.is_recording or self._process is None:
            return

        logger.info("Stopping recording (duration: %.1fs)", self.duration)
        # Send 'q' to ffmpeg stdin for graceful stop
        try:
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

        self._process = None
        self._start_time = 0

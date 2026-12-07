"""Bounded end-of-turn detection for 16 kHz, mono PCM."""
from collections import deque

import numpy as np

from backend.voice_models import SAMPLE_RATE


class TurnDetector:
    def __init__(self, rms_threshold: float = 0.018):
        self.threshold = rms_threshold
        self.reset()

    def reset(self):
        self.prefix = deque()
        self.prefix_size = 0
        self.audio = bytearray()
        self.silence = 0
        self.voiced = 0

    def push(self, pcm: bytes) -> bytes | None:
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if not samples.size:
            return None
        active = float(np.sqrt(np.mean(samples ** 2))) >= self.threshold
        if not self.audio:
            self.prefix.append(pcm)
            self.prefix_size += len(pcm)
            while len(self.prefix) > 1 and self.prefix_size > SAMPLE_RATE // 2:
                self.prefix_size -= len(self.prefix.popleft())
            if not active:
                return None
            self.audio.extend(b"".join(self.prefix))
        elif active or self.silence < SAMPLE_RATE // 4:
            self.audio.extend(pcm)
        if active:
            self.voiced += samples.size
            self.silence = 0
        else:
            self.silence += samples.size

        if self.silence < int(SAMPLE_RATE * 0.75) and len(self.audio) < 2 * SAMPLE_RATE * 14:
            return None
        turn = bytes(self.audio) if self.voiced >= int(SAMPLE_RATE * 0.20) else None
        self.reset()
        return turn

"""Local models for a short, English-only browser conversation."""
import asyncio
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import os
from pathlib import Path

import httpx
import numpy as np
from pydantic import BaseModel
from scipy.signal import resample_poly

SAMPLE_RATE = 16_000
OUTPUT_RATE = 48_000
SYSTEM_MESSAGE = {
    "role": "system",
    "content": (
        "You are a customer retention listening assistant. Reply only in English, in at most "
        "two short spoken sentences. Respond to what the speaker said and ask at most one "
        "relevant question. Remember facts from earlier turns. Do not claim access to an account "
        "or promise a discount, refund, retention outcome, or external action. Use plain text."
    ),
}


class LocalModels:
    def __init__(self):
        from faster_whisper import WhisperModel
        from piper import PiperVoice

        assets = Path(os.getenv("VOICE_ASSETS", ".voice/models"))
        self.whisper = WhisperModel(str(assets / "whisper"), device="cpu", compute_type="int8", cpu_threads=2)
        self.piper = PiperVoice.load(assets / "en_US-lessac-medium.onnx")

    def transcribe(self, pcm: bytes) -> str:
        waveform = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        segments, _ = self.whisper.transcribe(
            waveform, language="en", beam_size=2, condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()[:1200]

    def speak(self, text: str) -> bytes:
        sample_rate = self.piper.config.sample_rate
        samples = np.concatenate([chunk.audio_float_array for chunk in self.piper.synthesize(text)])
        audio = resample_poly(samples, OUTPUT_RATE, sample_rate)
        return np.rint(audio.clip(-1, 1) * 32767).astype("<i2").tobytes()


def _load():
    global _models
    _models = LocalModels()


def _invoke(operation, value):
    if operation == "transcribe":
        return _models.transcribe(value)
    if operation == "speak":
        return _models.speak(value)


class VoiceModels:
    """Keep ONNX Runtime out of the XGBoost process on Windows."""

    def __init__(self):
        self.pool = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"), initializer=_load)
        self.model = os.getenv("VOICE_OLLAMA_MODEL", "qwen2.5:0.5b")
        self.url = os.getenv("VOICE_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")

    async def start(self):
        await self.call("ready", None)

    async def call(self, operation, value):
        return await asyncio.get_running_loop().run_in_executor(self.pool, _invoke, operation, value)

    async def close(self):
        await asyncio.to_thread(self.pool.shutdown, cancel_futures=True)

    async def chat(self, messages: list[dict[str, str]], schema: type[BaseModel] | None = None) -> str:
        options = {
            "num_predict": 100 if schema is None else 360,
            "num_ctx": 2048 if schema is None else 4096,
            "num_gpu": int(os.getenv("VOICE_OLLAMA_GPU_LAYERS", "0")),
            "temperature": 0.2,
        }
        payload = {"model": self.model, "messages": messages, "stream": False, "options": options}
        if schema is not None:
            payload["format"] = schema.model_json_schema()
        async with httpx.AsyncClient(timeout=50, trust_env=False) as client:
            response = await client.post(self.url + "/api/chat", json=payload)
            response.raise_for_status()
            text = response.json()["message"]["content"].strip()
            if not text:
                raise ValueError("Ollama returned an empty reply")
            return text

    async def reply(self, history: list[dict[str, str]]) -> str:
        return (await self.chat([SYSTEM_MESSAGE, *history[-9:]]))[:500]

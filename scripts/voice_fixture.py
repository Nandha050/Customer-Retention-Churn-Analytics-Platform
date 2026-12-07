"""Generate two synthetic spoken turns for Edge's microphone fixture."""
from pathlib import Path
import wave

from backend.voice_models import LocalModels, OUTPUT_RATE

models = LocalModels()
out = Path(".voice/test-microphone.wav")
with wave.open(str(out), "wb") as wav:
    wav.setparams((1, 2, OUTPUT_RATE, 0, "NONE", "not compressed"))
    wav.writeframes(bytes(OUTPUT_RATE * 2 * 2))
    wav.writeframes(models.speak("My favorite color is blue. Please remember that. My monthly bill is too expensive."))
    wav.writeframes(bytes(OUTPUT_RATE * 2 * 18))
    wav.writeframes(models.speak("What is my favorite color?"))
    wav.writeframes(bytes(OUTPUT_RATE * 2 * 35))

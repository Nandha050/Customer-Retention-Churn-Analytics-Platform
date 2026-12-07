# Local voice conversation

The Voice conversation page sends English browser microphone audio over WebRTC to a private LiveKit room. The optional worker in the existing FastAPI app transcribes the audio with faster-whisper, sends the conversation context to local Ollama, and publishes Piper speech back as an audio track. Browser text and audio are both live. The voice process reads the existing operator credentials from `.env`. It uses a separate local port so the existing Docker API and database can keep running.

## Windows setup

From the repository root, with Python 3.12 and Ollama installed:

```powershell
python -m venv .venv-voice
.venv-voice\Scripts\python.exe -m pip install -r requirements-voice.txt
.venv-voice\Scripts\python.exe scripts/voice_local.py download
ollama pull qwen2.5:0.5b
```

Download the Windows AMD64 archive from [LiveKit Server v1.9.12](https://github.com/livekit/livekit/releases/tag/v1.9.12), check its SHA-256 against the release digest, and extract `livekit-server.exe` to `.voice/local/`. This directory and the downloaded weights are ignored by Git. Ollama must be running on `127.0.0.1:11434`. Use `ollama serve` in a separate terminal if the Ollama desktop service is stopped.

Start the regular backend with `docker compose up -d` if it isn't already running. In another PowerShell window run:

```powershell
.venv-voice\Scripts\python.exe scripts/voice_local.py serve
```

In the frontend terminal:

```powershell
npm.cmd --prefix frontend ci
$env:VOICE_BACKEND_URL = 'http://127.0.0.1:8001'
npm.cmd --prefix frontend run dev
```

Open [http://127.0.0.1:5173/#/voice](http://127.0.0.1:5173/#/voice). Enter your operator token in **Settings**, choose **Voice conversation**, and select **Start conversation**. Allow microphone access. Wait for **Listening**, speak one short English sentence, pause, and let the assistant finish. Ask a follow-up that refers to the previous turn. If playback is blocked, choose **Enable speaker**.

## Review feedback and build a plan

Open a scored customer and choose **Start voice conversation** to associate the UI with that customer. After the conversation, choose **End conversation**, then **Extract feedback**. Local Ollama proposes short price or service concern quotes from the speaker's recognized text. The voice API checks verbatim grounding and common complaint wording. This check may miss concerns phrased indirectly. Review the quote and category before selecting each item and choosing **Save selected feedback**. The normal API stores the selected items as customer feedback evidence. Open the customer investigation, run a new investigation, and generate a retention plan. The existing action approvals remain in force.

## Verification

`python -m pytest -q -p no:asyncio` exercises the backend, including voice role checks and silence detection. `npm.cmd --prefix frontend run build` and `npm.cmd --prefix frontend run lint` check the frontend.

The separate Playwright test uses Edge's microphone fixture to send two audible English turns over real WebRTC. It checks both transcripts, a context-dependent answer, and the incoming audio signal in the browser. Generate the fixture from the workspace root with the downloaded Piper model:

```powershell
.venv-voice\Scripts\python.exe -m scripts.voice_fixture
$env:VOICE_TEST_TOKEN = Read-Host 'Operator token for the running voice API'
npm.cmd --prefix frontend run test:voice
```

Alternatively, from inside `frontend` run `npx.cmd playwright test --config playwright.voice.config.ts`. The test owns port 5178 and expects a running voice API on port 8001.

For the optional write-path test, start the voice API with a disposable migrated database and an isolated operator token. Set `VOICE_TEST_WORKFLOW=1` in the test terminal. This test uploads sample customers, attaches reviewed voice evidence, and creates a plan. Use a disposable test database for this mode.

## Limits

- The launcher binds the voice API and LiveKit signaling to loopback. LiveKit uses TCP 7880–7881 and UDP 7882. A LAN or internet deployment requires a different WebRTC network and TLS configuration.
- English, one active session by default, and ten minutes per conversation. The worker listens for a pause and ignores input while generating or playing a reply. Interrupting the assistant mid-sentence is unsupported. Headphones reduce acoustic echo.
- Audio and full conversation context stay in memory. The browser transcript is cleared when a new conversation starts. Only explicitly selected feedback quotes are saved to the customer record. The voice assistant has no customer-facing execution tools.
- The speech weights and Ollama model are downloaded at setup. During a session, inference runs locally on CPU by default. `VOICE_OLLAMA_MODEL` and `VOICE_OLLAMA_URL` can override the default model and local Ollama endpoint. `VOICE_OLLAMA_GPU_LAYERS` can opt into GPU layers.

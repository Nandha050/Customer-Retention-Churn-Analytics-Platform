"""Download local speech weights or run the optional loopback-only voice API."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / ".voice" / "models"
VOICE = "en_US-lessac-medium"


def download():
    from huggingface_hub import hf_hub_download, snapshot_download

    ASSETS.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        "Systran/faster-whisper-base.en", local_dir=ASSETS / "whisper",
        allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"],
    )
    source = "en/en_US/lessac/medium/"
    for suffix in (".onnx", ".onnx.json"):
        asset = hf_hub_download("rhasspy/piper-voices", source + VOICE + suffix)
        shutil.copyfile(asset, ASSETS / (VOICE + suffix))


def load_api_keys():
    if os.getenv("CHURN_API_KEYS"):
        return
    env = ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "CHURN_API_KEYS":
                value = value.strip().strip("'")
                json.loads(value)
                os.environ[key.strip()] = value
                return
    raise SystemExit("Set CHURN_API_KEYS or run scripts/init_dev.py first.")


def serve(binary, port):
    import uvicorn

    load_api_keys()
    if not binary.is_file():
        raise SystemExit(f"LiveKit server binary not found: {binary}")
    with socket.socket() as signal_port:
        try:
            signal_port.bind(("127.0.0.1", 7880))
        except OSError as exc:
            raise SystemExit("Port 7880 is in use. Stop the previous local LiveKit instance.") from exc
    key, secret = secrets.token_hex(12), secrets.token_hex(32)
    os.environ.update(
        VOICE_ENABLED="1", VOICE_ASSETS=str(ASSETS),
        VOICE_LIVEKIT_URL="ws://127.0.0.1:7880",
        LIVEKIT_API_KEY=key, LIVEKIT_API_SECRET=secret,
    )
    with tempfile.TemporaryDirectory() as temporary:
        config = Path(temporary) / "livekit.yaml"
        config.write_text(
            f"port: 7880\nbind_addresses: [127.0.0.1]\nrtc:\n  tcp_port: 7881\n"
            f"  udp_port: 7882\n  node_ip: 127.0.0.1\n  stun_servers: [127.0.0.1:7882]\n"
            f"room:\n  max_participants: 2\nkeys:\n  {key}: {secret}\n",
            encoding="utf-8",
        )
        with subprocess.Popen(
            [str(binary), "--config", str(config)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as livekit:
            try:
                for _ in range(50):
                    if livekit.poll() is not None:
                        raise SystemExit(f"LiveKit exited during startup (code {livekit.returncode}).")
                    try:
                        with socket.create_connection(("127.0.0.1", 7880), timeout=0.2):
                            break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise SystemExit("LiveKit did not open its local signaling port.")
                uvicorn.run("backend.main:app", host="127.0.0.1", port=port)
            finally:
                if livekit.poll() is None:
                    livekit.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download")
    server = commands.add_parser("serve")
    executable = "livekit-server.exe" if os.name == "nt" else "livekit-server"
    server.add_argument("--livekit", type=Path, default=ROOT / ".voice" / "local" / executable)
    server.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    if args.command == "download":
        download()
    else:
        serve(args.livekit.resolve(), args.port)


if __name__ == "__main__":
    main()

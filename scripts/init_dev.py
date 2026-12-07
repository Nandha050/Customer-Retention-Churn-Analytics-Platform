"""Create local Docker credentials or rotate the browser access tokens."""

import argparse
import hashlib
import json
import secrets
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--rotate-tokens", action="store_true", help="Replace local bearer tokens in the existing .env.")
args = parser.parse_args()

tokens = {role: secrets.token_urlsafe(32) for role in ("operator", "approver")}
identities = {
    hashlib.sha256(token.encode()).hexdigest(): {"tenant": "demo", "user": "demo-" + role, "role": role}
    for role, token in tokens.items()
}
env_path = Path(".env")
keys = f"CHURN_API_KEYS='{json.dumps(identities, separators=(',', ':'))}'\n"
if args.rotate_tokens:
    if not env_path.is_file():
        parser.error(".env is missing. Run setup without --rotate-tokens first.")
    lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines) if line.lstrip().startswith("CHURN_API_KEYS=")]
    if len(matches) != 1:
        parser.error("Expected one CHURN_API_KEYS entry in .env.")
    lines[matches[0]] = keys
    env_path.write_text("".join(lines), encoding="utf-8")
else:
    try:
        with env_path.open("x", encoding="utf-8") as env:
            env.write(
                f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n"
                f"{keys}"
                "CHURN_TENANT_ACTIONS={}\n"
                "CHURN_CORS_ORIGINS=http://localhost:5173\n"
            )
    except FileExistsError:
        raise SystemExit(".env already exists. Use --rotate-tokens to generate replacement tokens.") from None

for role, token in tokens.items():
    print(f"{role} token: {token}")

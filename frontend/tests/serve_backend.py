"""Start the real FastAPI application with an isolated SQLite test database."""
import hashlib
import json
import os
import sys
import atexit
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from alembic import command
from alembic.config import Config

root = Path(__file__).resolve().parents[2]
os.chdir(root)
sys.path.insert(0, str(root))
database = TemporaryDirectory(prefix="retention-e2e-")
atexit.register(database.cleanup)
os.environ["DATABASE_URL"] = f"sqlite:///{Path(database.name, 'test.sqlite').as_posix()}"
os.environ["CHURN_TEST_SQLITE"] = "1"
os.environ.pop("CHURN_DISABLE_WORKER", None)
os.environ["CHURN_API_KEYS"] = json.dumps({
    hashlib.sha256(f"browser-test-{role}".encode()).hexdigest(): dict(tenant="browser-test", user=role, role=role)
    for role in ("operator", "approver")
})
command.upgrade(Config("alembic.ini"), "head")
uvicorn.run("backend.main:app", host="127.0.0.1", port=int(os.environ["TEST_API_PORT"]))

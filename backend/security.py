import hashlib
import hmac
import json
import os
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    tenant: str
    user: str
    role: str

    def require(self, *roles):
        if self.role not in roles:
            raise HTTPException(403, "Role does not permit this operation")


def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials:
        digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
        for key, identity in json.loads(os.getenv("CHURN_API_KEYS") or "{}").items():
            if hmac.compare_digest(digest, key):
                return Principal(**identity)
    raise HTTPException(401, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"})

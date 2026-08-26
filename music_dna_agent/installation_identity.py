"""Anonymous installation identity stored outside the application bundle."""

import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path


def normalize_gateway_url(value: str) -> str:
    """Return the canonical Gateway origin used to bind an installation token."""
    return value.strip().rstrip("/")


@dataclass(frozen=True, repr=False)
class InstallationIdentity:
    installation_uuid: str
    installation_id: str = ""
    token: str = ""
    gateway_url: str = ""

    def registered_for(self, gateway_url: str) -> bool:
        return bool(
            self.installation_id
            and self.token
            and self.gateway_url
            and normalize_gateway_url(self.gateway_url) == normalize_gateway_url(gateway_url)
        )

    def __repr__(self) -> str:
        registered = bool(self.token)
        return (
            f"InstallationIdentity(installation_uuid={self.installation_uuid!r}, "
            f"registered={registered!r})"
        )


class InstallationIdentityStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load_or_create(self) -> InstallationIdentity:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return InstallationIdentity(
                    installation_uuid=str(data["installation_uuid"]),
                    installation_id=str(data.get("installation_id", "")),
                    token=str(data.get("installation_token", data.get("token", ""))),
                    gateway_url=normalize_gateway_url(str(data.get("gateway_url", ""))),
                )
            except (OSError, ValueError, KeyError, TypeError):
                pass
        identity = InstallationIdentity(installation_uuid=str(uuid.uuid4()))
        self.save(identity)
        return identity

    def load_for_gateway(self, gateway_url: str) -> InstallationIdentity:
        """Load only registration credentials issued for the current Gateway."""
        identity = self.load_or_create()
        normalized_url = normalize_gateway_url(gateway_url)
        if identity.registered_for(normalized_url):
            return identity
        unregistered = InstallationIdentity(
            installation_uuid=identity.installation_uuid,
            gateway_url=normalized_url,
        )
        if identity != unregistered:
            self.save(unregistered)
        return unregistered

    def clear_registration(self, gateway_url: str) -> InstallationIdentity:
        """Preserve the anonymous UUID while invalidating Gateway credentials."""
        identity = self.load_or_create()
        unregistered = InstallationIdentity(
            installation_uuid=identity.installation_uuid,
            gateway_url=normalize_gateway_url(gateway_url),
        )
        self.save(unregistered)
        return unregistered

    def save(self, identity: InstallationIdentity) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "installation_uuid": identity.installation_uuid,
                    "installation_id": identity.installation_id,
                    "installation_token": identity.token,
                    "gateway_url": normalize_gateway_url(identity.gateway_url),
                }
            ),
            encoding="utf-8",
        )
        os.chmod(self.path, 0o600)

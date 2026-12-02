"""Credential storage specific to Windows Credential Manager."""

from integrations.http import IntegrationError


def _vault():
    try:
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    except Exception as exc:
        raise IntegrationError("Windows Credential Manager is unavailable. Install integration dependencies.") from exc


def load(account: str) -> str | None:
    """Read one integration credential from the Windows vault."""
    try:
        return _vault().get_password("LEO Desktop Integrations", account)
    except Exception as exc:
        raise IntegrationError("Could not read Windows Credential Manager.") from exc


def save(account: str, secret: str) -> None:
    """Save one integration credential to the Windows vault."""
    try:
        _vault().set_password("LEO Desktop Integrations", account, secret)
    except Exception as exc:
        raise IntegrationError("Could not write Windows Credential Manager.") from exc

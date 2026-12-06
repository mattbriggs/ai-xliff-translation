"""Provider selection and credential resolution (REQ-031, REQ-036).

Credentials are read from an environment variable *named* in the configuration;
the value is wrapped in :class:`pydantic.SecretStr` and never stored in a
``JobConfig`` or report. No hosted-service adapter ships with this release:
the project has not approved one (see ``site/decisions.md``).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from pydantic import SecretStr

from xliff_ai.adapters.provider_command import CommandProvider
from xliff_ai.adapters.provider_pseudo import PseudoProvider
from xliff_ai.domain.errors import ConfigError
from xliff_ai.ports.provider import TranslationProvider

KNOWN_PROVIDERS = ("pseudo", "command")


def resolve_credential(
    env_name: str | None, env: Mapping[str, str] | None = None
) -> SecretStr | None:
    """Return the secret named by ``env_name`` or ``None`` if none is configured.

    :raises ConfigError: If a name is configured but the variable is unset/empty.
    """
    if not env_name:
        return None
    value = (os.environ if env is None else env).get(env_name)
    if not value:
        raise ConfigError(f"credential environment variable {env_name!r} is not set")
    return SecretStr(value)


def create_provider(
    provider_id: str,
    options: dict[str, Any],
    credential_env: str | None = None,
    env: Mapping[str, str] | None = None,
) -> TranslationProvider:
    """Build the adapter for ``provider_id``.

    :raises ConfigError: For an unknown provider or invalid options.
    """
    if provider_id == "pseudo":
        return PseudoProvider()
    if provider_id == "command":
        return CommandProvider(options, resolve_credential(credential_env, env))
    raise ConfigError(
        f"unknown provider {provider_id!r}; known providers: {', '.join(KNOWN_PROVIDERS)}"
    )

"""Generic subprocess adapter for a local model wrapper or script.

Contract with the external command (documented in ``site/operations.md``):

* stdin: one JSON object with ``instruction`` (the versioned prompt) and the
  :class:`~xliff_ai.contracts.provider.TranslationRequest` fields.
* stdout: one JSON object ``{"candidate_text": str, "provider_attempt_id": str?}``.
* exit status ``0`` success; ``10`` rate limited; ``11`` authentication failed;
  anything else non-zero is "unavailable".

The adapter does not run a shell, never logs stdin/stdout/stderr, and passes a
configured credential to the command only through the ``XLIFF_AI_CREDENTIAL``
environment variable. The operator must declare ``data_handling`` because the
pipeline cannot know where the command sends text.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
from typing import Any, Literal

from pydantic import SecretStr

from xliff_ai.contracts.provider import (
    ProviderError,
    ProviderErrorCode,
    TranslationCandidate,
    TranslationRequest,
)
from xliff_ai.domain.errors import ConfigError
from xliff_ai.prompts import load_prompt

_EXIT_CODES = {10: ProviderErrorCode.RATE_LIMIT, 11: ProviderErrorCode.AUTHENTICATION}


class CommandProvider:
    """Runs a configured command once per request."""

    provider_id = "command"
    adapter_version = "1"

    def __init__(self, options: dict[str, Any], credential: SecretStr | None = None) -> None:
        command = options.get("command")
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(c, str) for c in command)
        ):
            raise ConfigError("provider 'command' requires option 'command': a list of strings")
        handling = options.get("data_handling")
        if handling not in ("local", "hosted"):
            raise ConfigError("provider 'command' requires option 'data_handling': local|hosted")
        self.data_handling: Literal["local", "hosted"] = handling
        self._command = command
        try:
            self._timeout = float(options.get("timeout_seconds", 60))
            self._max_bytes = int(options.get("max_response_bytes", 1024 * 1024))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ConfigError(
                "provider command timeout and response limit must be numeric"
            ) from exc
        if not math.isfinite(self._timeout) or self._timeout <= 0 or self._max_bytes <= 0:
            raise ConfigError("provider command timeout and response limit must be positive")
        self._credential = credential
        self._prompt = load_prompt()

    def translate(self, request: TranslationRequest) -> TranslationCandidate | ProviderError:
        """Invoke the command and map its result to the port's typed outcomes."""
        cid = request.correlation_id
        payload = json.dumps(
            {"instruction": self._prompt, **request.model_dump(mode="json")}
        ).encode("utf-8")
        env = dict(os.environ)
        if self._credential is not None:
            env["XLIFF_AI_CREDENTIAL"] = self._credential.get_secret_value()
        try:
            done = subprocess.run(  # noqa: S603 - argv list, shell disabled by design
                self._command,
                input=payload,
                capture_output=True,
                timeout=self._timeout,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ProviderError(correlation_id=cid, code=ProviderErrorCode.TIMEOUT,
                                 message="command timed out")
        except OSError:
            return ProviderError(correlation_id=cid, code=ProviderErrorCode.UNAVAILABLE,
                                 message="command could not be started")
        if done.returncode != 0:
            code = _EXIT_CODES.get(done.returncode, ProviderErrorCode.UNAVAILABLE)
            return ProviderError(correlation_id=cid, code=code,
                                 message=f"command exited with status {done.returncode}")
        if len(done.stdout) > self._max_bytes:
            return ProviderError(correlation_id=cid, code=ProviderErrorCode.INVALID_RESPONSE,
                                 message="command output exceeds max_response_bytes")
        try:
            data = json.loads(done.stdout.decode("utf-8"))
            text = data["candidate_text"]
            if not isinstance(text, str):
                raise TypeError
            attempt_id = str(data.get("provider_attempt_id") or "command")
        except (ValueError, KeyError, TypeError):
            return ProviderError(correlation_id=cid, code=ProviderErrorCode.INVALID_RESPONSE,
                                 message="command output is not the expected JSON")
        return TranslationCandidate(correlation_id=cid, candidate_text=text,
                                    provider_attempt_id=attempt_id)

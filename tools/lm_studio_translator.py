#!/usr/bin/env python3

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

TOKEN_SCAN_RE = re.compile(r"⟦[^⟦⟧]*⟧|[⟦⟧]")

Completion = Callable[..., tuple[str, str]]


def token_issues(candidate: str, expected_tokens: list[str]) -> dict[str, list[str]]:
    """Describe protected tokens that a model omitted, duplicated, or invented."""
    observed = TOKEN_SCAN_RE.findall(candidate)
    expected = set(expected_tokens)
    return {
        "missing": [token for token in expected_tokens if observed.count(token) == 0],
        "duplicated": [token for token in expected_tokens if observed.count(token) > 1],
        "unexpected": [token for token in observed if token not in expected],
    }


def repair_instruction(
    *, protected_text: str, expected_tokens: list[str], issues: dict[str, list[str]]
) -> str:
    """Build explicit feedback for a candidate that damaged protected tokens."""
    details = [
        f"{name}: {json.dumps(tokens, ensure_ascii=False)}"
        for name, tokens in issues.items()
        if tokens
    ]
    return "\n".join(
        [
            "Your previous translation failed protected-token validation.",
            *details,
            "Return a corrected translation only, with no explanation or quotation marks.",
            "Copy every required token exactly once, including the Unicode bracket characters.",
            "Do not add any other bracketed tokens.",
            f"Required tokens: {json.dumps(expected_tokens, ensure_ascii=False)}",
            f"Protected source text: {json.dumps(protected_text, ensure_ascii=False)}",
        ]
    )


def chat_completion(
    *,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    credential: str | None,
    timeout: float,
) -> tuple[str, str]:
    """Request one non-streaming OpenAI-compatible LM Studio completion."""
    body = {
        "model": model,
        "temperature": 0,
        "stream": False,
        "messages": messages,
    }
    headers = {"Content-Type": "application/json"}
    if credential:
        headers["Authorization"] = f"Bearer {credential}"

    http_request = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(http_request, timeout=timeout) as response:
        result: dict[str, Any] = json.load(response)

    candidate = result["choices"][0]["message"]["content"]
    if not isinstance(candidate, str):
        raise ValueError("LM Studio returned non-text content")
    return candidate.strip(), str(result.get("id", "lm-studio"))


def translate_with_repairs(
    request_data: dict[str, Any],
    *,
    model: str,
    base_url: str,
    credential: str | None,
    timeout: float,
    token_retry_limit: int,
    completion: Completion = chat_completion,
) -> tuple[str, str]:
    """Translate once, adding token-specific feedback after invalid candidates."""
    protected_text = request_data["protected_text"]
    raw_tokens = request_data["expected_tokens"]
    if not isinstance(protected_text, str) or not isinstance(raw_tokens, list):
        raise ValueError("invalid command-provider request")
    if not all(isinstance(token, str) for token in raw_tokens):
        raise ValueError("invalid expected_tokens")

    # Present tokens in source order even though the provider contract transports
    # them as a set. This makes paired opening/closing tokens easier to copy.
    expected_tokens = sorted(set(raw_tokens), key=protected_text.find)
    unit = {
        "source_locale": request_data["source_locale"],
        "target_locale": request_data["target_locale"],
        "protected_text": protected_text,
        "expected_tokens": expected_tokens,
    }
    messages = [
        {"role": "system", "content": request_data["instruction"]},
        {"role": "user", "content": json.dumps(unit, ensure_ascii=False)},
    ]

    candidate = ""
    attempt_id = "lm-studio"
    for attempt in range(token_retry_limit + 1):
        candidate, attempt_id = completion(
            base_url=base_url,
            model=model,
            messages=messages,
            credential=credential,
            timeout=timeout,
        )
        issues = token_issues(candidate, expected_tokens)
        if not any(issues.values()) or attempt == token_retry_limit:
            return candidate, attempt_id
        messages.extend(
            [
                {"role": "assistant", "content": candidate},
                {
                    "role": "user",
                    "content": repair_instruction(
                        protected_text=protected_text,
                        expected_tokens=expected_tokens,
                        issues=issues,
                    ),
                },
            ]
        )

    raise AssertionError("token retry loop did not return")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--base-url",
        default="http://localhost:1234/v1",
    )
    parser.add_argument("--request-timeout", type=float, default=120)
    parser.add_argument(
        "--token-retry-limit",
        type=int,
        default=2,
        help="corrective retries when the model damages protected tokens",
    )
    args = parser.parse_args()

    if args.request_timeout <= 0 or args.token_retry_limit < 0:
        parser.error("request timeout must be positive and token retry limit nonnegative")

    request_data = json.load(sys.stdin)
    credential = os.environ.get("XLIFF_AI_CREDENTIAL")

    try:
        candidate, provider_attempt_id = translate_with_repairs(
            request_data,
            model=args.model,
            base_url=args.base_url,
            credential=credential,
            timeout=args.request_timeout,
            token_retry_limit=args.token_retry_limit,
        )
    except urllib.error.HTTPError as exc:
        # The command-provider contract maps exit 11 to authentication failure.
        return 11 if exc.code in (401, 403) else 1
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        return 1

    print(
        json.dumps(
            {
                "candidate_text": candidate,
                "provider_attempt_id": provider_attempt_id,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

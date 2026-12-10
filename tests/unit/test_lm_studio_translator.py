from __future__ import annotations

from typing import Any

from tools.lm_studio_translator import token_issues, translate_with_repairs


def test_token_issues_reports_missing_duplicate_and_unexpected() -> None:
    assert token_issues("⟦1⟧texto⟦1⟧ ⟦99/⟧", ["⟦1⟧", "⟦/1⟧"]) == {
        "missing": ["⟦/1⟧"],
        "duplicated": ["⟦1⟧"],
        "unexpected": ["⟦99/⟧"],
    }


def test_translate_with_repairs_gives_model_token_specific_feedback() -> None:
    candidates = iter(
        [
            ("No use la motosierra.", "first"),
            ("No use la ⟦1⟧motosierra⟦/1⟧.", "repaired"),
        ]
    )
    calls: list[list[dict[str, str]]] = []

    def completion(**kwargs: Any) -> tuple[str, str]:
        calls.append(list(kwargs["messages"]))
        return next(candidates)

    candidate, attempt_id = translate_with_repairs(
        {
            "instruction": "Translate and preserve tokens.",
            "source_locale": "en",
            "target_locale": "es",
            "protected_text": "Do not use the ⟦1⟧chainsaw⟦/1⟧.",
            # Deliberately reverse the transported set order.
            "expected_tokens": ["⟦/1⟧", "⟦1⟧"],
        },
        model="test-model",
        base_url="http://localhost:1234/v1",
        credential=None,
        timeout=120,
        token_retry_limit=2,
        completion=completion,
    )

    assert candidate == "No use la ⟦1⟧motosierra⟦/1⟧."
    assert attempt_id == "repaired"
    assert len(calls) == 2
    assert len(calls[0]) == 2
    assert calls[1][-2] == {"role": "assistant", "content": "No use la motosierra."}
    assert "missing: [\"⟦1⟧\", \"⟦/1⟧\"]" in calls[1][-1]["content"]


def test_translate_with_repairs_returns_last_invalid_candidate_for_pipeline() -> None:
    responses = iter([("sin token", "first"), ("todavía sin token", "last")])

    def completion(**_: Any) -> tuple[str, str]:
        return next(responses)

    candidate, attempt_id = translate_with_repairs(
        {
            "instruction": "Translate and preserve tokens.",
            "source_locale": "en",
            "target_locale": "es",
            "protected_text": "⟦1⟧chainsaw⟦/1⟧",
            "expected_tokens": ["⟦1⟧", "⟦/1⟧"],
        },
        model="test-model",
        base_url="http://localhost:1234/v1",
        credential=None,
        timeout=120,
        token_retry_limit=1,
        completion=completion,
    )

    assert (candidate, attempt_id) == ("todavía sin token", "last")

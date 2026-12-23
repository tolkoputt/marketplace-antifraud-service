import pytest

from src.domain.hashing import compute_content_hash
from src.domain.policy import CATEGORIES, build_policy


def test_allow_when_below_thresholds() -> None:
    policy = build_policy()
    decision = policy.evaluate({category: 0.01 for category in CATEGORIES})

    assert decision.decision == "allow"
    assert decision.reason_categories == []
    assert decision.reason is None


def test_block_reason_is_deterministic_and_ordered() -> None:
    policy = build_policy()
    probabilities = {category: 0.01 for category in CATEGORIES}
    probabilities["spam"] = 0.9
    probabilities["fraud"] = 0.95
    probabilities["threats"] = 0.8

    decision = policy.evaluate(probabilities)

    assert decision.decision == "block"
    assert decision.reason_categories == ["fraud", "spam", "threats"]
    assert decision.reason == (
        "Объявление заблокировано: обнаружены признаки мошенничества; "
        "признаки спама или повторяющихся сообщений; содержатся угрозы."
    )


def test_fraud_threshold_is_stricter_than_others() -> None:
    policy = build_policy()
    probabilities = {category: 0.01 for category in CATEGORIES}
    probabilities["fraud"] = 0.75

    decision = policy.evaluate(probabilities)

    assert decision.decision == "allow"
    assert decision.uncertain_categories == ["fraud"]


def test_watch_zone_is_tracked() -> None:
    policy = build_policy()
    probabilities = {category: 0.01 for category in CATEGORIES}
    probabilities["spam"] = 0.5

    decision = policy.evaluate(probabilities)

    assert decision.decision == "allow"
    assert decision.uncertain_categories == ["spam"]


def test_invalid_probabilities_rejected() -> None:
    policy = build_policy()
    probabilities = {category: 0.01 for category in CATEGORIES}
    probabilities["fraud"] = 1.5

    with pytest.raises(ValueError):
        policy.evaluate(probabilities)


def test_invalid_thresholds_rejected() -> None:
    with pytest.raises(ValueError):
        build_policy(block_thresholds={"fraud": 0.5})
    with pytest.raises(ValueError):
        build_policy(
            block_thresholds={"spam": 0.5},
            watch_thresholds={"spam": 0.6},
        )
    with pytest.raises(ValueError):
        build_policy(block_thresholds={"unknown": 0.5})


def test_content_hash_is_stable_and_content_sensitive() -> None:
    first = compute_content_hash(
        title="T",
        description="d",
        price=100,
        category="c",
        city="x",
    )
    second = compute_content_hash(
        title="T",
        description="d",
        price=100,
        category="c",
        city="x",
    )
    changed = compute_content_hash(
        title="T2",
        description="d",
        price=100,
        category="c",
        city="x",
    )

    assert first == second
    assert first != changed
    assert len(first) == 64

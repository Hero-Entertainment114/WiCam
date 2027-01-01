from __future__ import annotations

import pytest

from security_challenge import build_session_challenge


def test_session_challenge_has_four_unique_codes_and_single_answer():
    challenge = build_session_challenge(b"test-certificate", "0123456789abcdef0123456789abcdef")
    assert len(challenge.options) == 4
    assert len(set(challenge.options)) == 4
    assert 0 <= challenge.answer_index < 4
    assert all(len(value) == 9 and value[4] == "-" for value in challenge.options)


def test_challenge_is_deterministic_for_same_certificate_and_nonce():
    nonce = "a" * 32
    assert build_session_challenge(b"cert", nonce) == build_session_challenge(b"cert", nonce)


def test_challenge_changes_for_each_nonce_or_certificate():
    a = build_session_challenge(b"cert-a", "a" * 32)
    b = build_session_challenge(b"cert-a", "b" * 32)
    c = build_session_challenge(b"cert-b", "a" * 32)
    assert (a.options, a.answer_index) != (b.options, b.answer_index)
    assert (a.options, a.answer_index) != (c.options, c.answer_index)


@pytest.mark.parametrize("nonce", ["", "a" * 31, "A" * 32, "z" * 32, "0" * 33])
def test_invalid_nonce_rejected(nonce: str):
    with pytest.raises(ValueError):
        build_session_challenge(b"cert", nonce)


def test_nonce_is_per_session_and_changes_the_order_or_codes() -> None:
    certificate = b"example-certificate-der"
    first = build_session_challenge(certificate, "0123456789abcdef0123456789abcdef")
    second = build_session_challenge(certificate, "fedcba9876543210fedcba9876543210")
    assert first.options != second.options


def test_challenge_contains_four_unique_fixed_format_codes() -> None:
    challenge = build_session_challenge(b"cert", "00112233445566778899aabbccddeeff")
    assert len(challenge.options) == 4
    assert len(set(challenge.options)) == 4
    assert all(len(value) == 9 and value[4] == "-" for value in challenge.options)
    assert 0 <= challenge.answer_index < 4


def test_cross_platform_challenge_vector_matches_android_kotlin() -> None:
    # Fixed vector was also executed with Kotlin's Tls.sessionChallenge implementation.
    challenge = build_session_challenge(
        bytes(range(10)),
        "0123456789abcdef0123456789abcdef",
    )
    assert challenge.options == (
        "DA51-9479",
        "257B-1367",
        "B3E6-51BF",
        "373D-5474",
    )
    assert challenge.answer_index == 1

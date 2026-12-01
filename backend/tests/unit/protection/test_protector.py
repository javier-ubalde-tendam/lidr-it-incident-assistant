import logging
from collections.abc import Callable

import pytest

from incident_assistant.protection.protector import (
    DataProtector,
    ProtectedText,
    ProtectionFinding,
)
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRETS, ticket_with_sensitive_data

SECRET_VALUES = {
    "password": "Hunter2-ficticia-0001",
    "api_key": "sk-ficticia-0000000000000000000000",
    "bearer": "ficticio.token.0000000000000000",
    "jwt": FICTITIOUS_SECRETS["jwt"],
    "private_key": "RklDVElDSU8tMDAwMC1OTy1FUy1VTkEtQ0xBVkU=",
    "connection_string": "usuario:clave-ficticia",
}
SENSITIVE_VALUES = [*SECRET_VALUES.values(), *FICTITIOUS_PII.values()]
SAMPLE_TEXT = str(ticket_with_sensitive_data()["description"])
Protect = Callable[[str], ProtectedText]
PROTECTORS: list[Protect] = [DataProtector().mask_secrets, DataProtector().anonymize_for_external]


@pytest.mark.req("FR-019")
def test_sample_text_contains_every_sensitive_value() -> None:
    assert all(value in SAMPLE_TEXT for value in SENSITIVE_VALUES)


@pytest.mark.req("FR-019", "FR-019a")
def test_mask_secrets_masks_secrets_and_keeps_personal_data() -> None:
    result = DataProtector().mask_secrets(SAMPLE_TEXT)

    assert not any(value in result.text for value in SECRET_VALUES.values())
    assert all(value in result.text for value in FICTITIOUS_PII.values())
    assert {finding.kind for finding in result.findings} == {"secret"}
    assert {finding.category for finding in result.findings} == {
        "password",
        "api_key",
        "bearer_token",
        "jwt",
        "private_key",
        "connection_string",
    }


@pytest.mark.req("FR-019", "FR-019a")
def test_anonymize_for_external_removes_personal_data_and_secrets() -> None:
    result = DataProtector().anonymize_for_external(SAMPLE_TEXT)

    assert not any(value in result.text for value in SENSITIVE_VALUES)
    for marker in ("[EMAIL]", "[PHONE]", "[NATIONAL_ID]", "[IBAN]", "[CARD]", "[SECRET:password]"):
        assert marker in result.text
    assert {(f.kind, f.category) for f in result.findings} == {
        ("secret", "password"),
        ("secret", "api_key"),
        ("secret", "bearer_token"),
        ("secret", "jwt"),
        ("secret", "private_key"),
        ("secret", "connection_string"),
        ("pii", "email"),
        ("pii", "phone"),
        ("pii", "national_id"),
        ("pii", "iban"),
        ("pii", "card"),
    }


@pytest.mark.req("FR-019a")
def test_anonymization_preserves_ips_hosts_paths_and_person_names() -> None:
    text = "Ana García (10.1.2.3, srv-01.corp.invalid, /srv/app) escribe desde ana@example.invalid"

    result = DataProtector().anonymize_for_external(text)

    assert (
        result.text == "Ana García (10.1.2.3, srv-01.corp.invalid, /srv/app) escribe desde [EMAIL]"
    )


@pytest.mark.req("FR-019", "FR-019a", "FR-020")
@pytest.mark.parametrize("protect", PROTECTORS)
def test_protection_is_deterministic(protect: Protect) -> None:
    first = protect(SAMPLE_TEXT)
    second = protect(SAMPLE_TEXT)

    assert first == second
    assert [f.category for f in first.findings] == [f.category for f in second.findings]


@pytest.mark.req("FR-019", "FR-019a", "FR-020")
@pytest.mark.parametrize("protect", PROTECTORS)
def test_protection_is_idempotent_and_markers_are_not_detected_again(protect: Protect) -> None:
    once = protect(SAMPLE_TEXT)
    twice = protect(once.text)

    assert twice.text == once.text
    assert twice.findings == ()


@pytest.mark.req("FR-019", "FR-019a")
def test_chaining_mask_secrets_then_anonymize_equals_anonymize_alone() -> None:
    protector = DataProtector()

    chained = protector.anonymize_for_external(protector.mask_secrets(SAMPLE_TEXT).text)

    assert chained.text == protector.anonymize_for_external(SAMPLE_TEXT).text


@pytest.mark.req("FR-019", "FR-019a", "FR-020")
@pytest.mark.parametrize("protect", PROTECTORS)
def test_findings_carry_category_and_occurrences_but_never_the_value(protect: Protect) -> None:
    result = protect(SAMPLE_TEXT)
    rendered = repr(result.findings) + str(result.findings)

    assert result.findings
    assert all(isinstance(f, ProtectionFinding) and f.occurrences >= 1 for f in result.findings)
    assert not any(value in rendered for value in SENSITIVE_VALUES)
    assert not any(value in rendered for value in SECRET_VALUES.values())


@pytest.mark.req("FR-019", "FR-019a")
def test_occurrences_count_repeated_detections_per_kind_and_category() -> None:
    text = "a@x.invalid y b@y.invalid; password=uno1 pwd=dos2"

    result = DataProtector().anonymize_for_external(text)

    assert result.text == "[EMAIL] y [EMAIL]; password=[SECRET:password] pwd=[SECRET:password]"
    assert result.findings == (
        ProtectionFinding(kind="secret", category="password", occurrences=2),
        ProtectionFinding(kind="pii", category="email", occurrences=2),
    )


@pytest.mark.req("FR-019", "FR-019a")
@pytest.mark.parametrize("protect", PROTECTORS)
@pytest.mark.parametrize(
    "text", ["", "   ", "Texto sin datos sensibles.", "INC0012345 en 10.0.0.1"]
)
def test_text_without_sensitive_data_is_returned_unchanged_without_findings(
    protect: Protect, text: str
) -> None:
    assert protect(text) == ProtectedText(text=text, findings=())


@pytest.mark.req("FR-020")
@pytest.mark.parametrize("protect", PROTECTORS)
def test_protection_does_not_log_or_warn_with_the_processed_text(
    protect: Protect, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        protect(SAMPLE_TEXT)

    assert caplog.records == []


@pytest.mark.req("FR-019", "FR-019a", "FR-020")
def test_protected_text_is_immutable() -> None:
    result = DataProtector().mask_secrets("password=abc123")

    with pytest.raises(AttributeError):
        result.text = "otro"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        result.findings[0].category = "otro"  # type: ignore[misc]

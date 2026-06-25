from __future__ import annotations

from jmail_utils.corpus.source_artifacts import detect_source_artifact_markers, repair_source_artifacts


def test_detects_strict_source_markers_with_normal_boundaries() -> None:
    body = "CONFIDENTIAL\nDB-SDNY-0057569\nSDNY_GM_00203753\nEFTA01366063\nEFTA_00115048\nEFTA_R1_00122444"

    markers = detect_source_artifact_markers(body)

    assert [marker.marker for marker in markers] == [
        "DB-SDNY-0057569",
        "SDNY_GM_00203753",
        "EFTA01366063",
        "EFTA_00115048",
        "EFTA_R1_00122444",
    ]
    assert [marker.marker_type for marker in markers] == [
        "db_sdny",
        "sdny_gm",
        "efta",
        "efta_underscore",
        "efta_r1",
    ]


def test_detects_marker_after_literal_escaped_newline_separator() -> None:
    body = "DB-SDNY-0057569\\nSDNY_GM_00203753\\nEFTA01366063"

    markers = detect_source_artifact_markers(body)

    assert [marker.marker for marker in markers] == ["DB-SDNY-0057569", "SDNY_GM_00203753", "EFTA01366063"]
    assert {marker.separator_style for marker in markers} == {"escaped_newline"}


def test_rejects_alphanumeric_glued_tracking_url_false_positive() -> None:
    body = "https://example.invalid/x&c=_f-_9WaNk-1EFTA_R1_00122444EFTA01791963hvQhsgNW5"

    assert detect_source_artifact_markers(body) == ()


def test_repair_rejects_alphanumeric_glued_marker_run() -> None:
    body = "https://example.invalid/path/abcDB-SDNY-0057569\\nvalue"

    result = repair_source_artifacts(body)

    assert result.changed is False
    assert result.cleaned_body == body


def test_repair_removes_markers_without_removing_surrounding_body() -> None:
    body = "Please process the attached wire.\\nDB-SDNY-0057569\\nSDNY_GM_00203753\\nEFTA01366063"

    result = repair_source_artifacts(body)

    assert result.changed is True
    assert [marker.marker for marker in result.markers] == [
        "DB-SDNY-0057569",
        "SDNY_GM_00203753",
        "EFTA01366063",
    ]
    assert "Please process the attached wire." in result.cleaned_body
    assert "DB-SDNY-0057569" not in result.cleaned_body
    assert "SDNY_GM_00203753" not in result.cleaned_body
    assert "EFTA01366063" not in result.cleaned_body


def test_repair_removes_confidential_line_attached_to_source_marker_footer() -> None:
    body = """Please process the attached wire.

CONFIDENTIAL

SDNY_GM_00203753
EFTA01366063
"""

    result = repair_source_artifacts(body)

    assert result.changed is True
    assert result.cleaned_body == "Please process the attached wire."


def test_repair_removes_escaped_confidential_line_attached_to_marker_footer() -> None:
    body = "Please process the attached wire.\\nCONFIDENTIAL\\nSDNY_GM_00203753\\nEFTA01366063"

    result = repair_source_artifacts(body)

    assert result.changed is True
    assert result.cleaned_body == "Please process the attached wire."


def test_repair_preserves_confidential_without_source_marker_footer() -> None:
    body = "Please keep this confidential.\n\nCONFIDENTIAL"

    result = repair_source_artifacts(body)

    assert result.changed is False
    assert result.cleaned_body == body

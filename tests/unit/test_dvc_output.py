"""Tests for the bounded, versioned DVC output envelopes."""

from __future__ import annotations

import pytest

from agentic_researcher.adapters.dvc.output import (
    MAX_JSON_BYTES,
    MAX_SAFE_JSON_INTEGER,
    MAX_TEXT_BYTES,
    MAX_TEXT_LINE_BYTES,
    MAX_TEXT_LINES,
    MAX_VERSION_BYTES,
    DvcJsonArray,
    DvcJsonObject,
    DvcOutputError,
    decode_bounded_text,
    decode_json_object,
    decode_version_line,
)


def test_version_output_is_one_bounded_trimmed_utf8_line() -> None:
    assert decode_version_line(b"3.67.1\n") == "3.67.1"

    rejected = (
        b" 3.67.1\n",
        b"3.67.1\nextra\n",
        b"\xff",
        b"3" * (MAX_VERSION_BYTES + 1),
    )
    for payload in rejected:
        with pytest.raises(DvcOutputError):
            decode_version_line(payload)


def test_bounded_text_enforces_bytes_lines_line_bytes_and_utf8() -> None:
    assert decode_bounded_text(b"stage-a\nstage-b\n") == ("stage-a\nstage-b\n")

    rejected = (
        b"x" * (MAX_TEXT_BYTES + 1),
        b"\n" * MAX_TEXT_LINES,
        b"x" * (MAX_TEXT_LINE_BYTES + 1),
        b"\xff",
    )
    for payload in rejected:
        with pytest.raises(DvcOutputError):
            decode_bounded_text(payload)


def test_json_is_strict_bounded_and_frozen() -> None:
    parsed = decode_json_object(
        b'{"revision":"0123","metrics":[1,2.5,true,null,{"value":"ok"}]}'
    )

    assert parsed == DvcJsonObject(
        (
            ("revision", "0123"),
            (
                "metrics",
                DvcJsonArray(
                    (
                        1,
                        2.5,
                        True,
                        None,
                        DvcJsonObject((("value", "ok"),)),
                    )
                ),
            ),
        )
    )


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (b'{"value":1,"value":2}', "json-output-duplicate-member"),
        (b'{"value":NaN}', "json-output-non-finite-number"),
        (b'{"value":1e999}', "json-output-non-finite-number"),
        (
            f'{{"value":{MAX_SAFE_JSON_INTEGER + 1}}}'.encode(),
            "json-output-unsafe-integer",
        ),
        (b'{"value":1} trailing', "json-output-malformed-or-trailing"),
        (b"[1,2,3]", "json-output-root-not-object"),
        (b'"scalar"', "json-output-root-not-object"),
        (b"\xff", "output-not-utf8"),
    ],
)
def test_json_rejects_values_outside_the_admitted_envelope(
    payload: bytes, reason: str
) -> None:
    with pytest.raises(DvcOutputError) as caught:
        decode_json_object(payload)

    assert caught.value.reason == reason


def test_json_byte_bound_is_checked_before_parsing() -> None:
    with pytest.raises(DvcOutputError) as caught:
        decode_json_object(b" " * (MAX_JSON_BYTES + 1))

    assert caught.value.reason == "json-output-too-large"

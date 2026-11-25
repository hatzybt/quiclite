"""Tests for quiclite.wire.errors (task A-W1-05)."""

from __future__ import annotations

import pytest

from quiclite.wire.errors import (
    ERR_FLOW_CONTROL,
    ERR_HANDSHAKE_FAILED,
    ERR_IDLE_TIMEOUT,
    ERR_INTERNAL,
    ERR_NO_ERROR,
    ERR_PROTOCOL_VIOLATION,
    AuthError,
    DecodeError,
    ProtocolError,
    QuicLiteError,
    ReceiveWindowExceeded,
)


@pytest.mark.parametrize(
    "error_class",
    [DecodeError, AuthError, ProtocolError, ReceiveWindowExceeded],
)
def test_error_is_subclass_of_quiclite_error(error_class: type[Exception]) -> None:
    """Every public error type inherits from QuicLiteError."""
    assert issubclass(error_class, QuicLiteError)


def test_quiclite_error_is_an_exception() -> None:
    """The base class is a normal Exception, so it can be raised and caught."""
    assert issubclass(QuicLiteError, Exception)


def test_error_codes_match_wire_format_section_7() -> None:
    """ERR_* constants use the numbers from docs/spec/01-wire-format.md section 7."""
    assert ERR_NO_ERROR == 0
    assert ERR_INTERNAL == 1
    assert ERR_PROTOCOL_VIOLATION == 2
    assert ERR_FLOW_CONTROL == 3
    assert ERR_HANDSHAKE_FAILED == 4
    assert ERR_IDLE_TIMEOUT == 0x100


def test_error_codes_are_unique() -> None:
    """No two error codes share a number (0x100 is local-only)."""
    codes = [
        ERR_NO_ERROR,
        ERR_INTERNAL,
        ERR_PROTOCOL_VIOLATION,
        ERR_FLOW_CONTROL,
        ERR_HANDSHAKE_FAILED,
        ERR_IDLE_TIMEOUT,
    ]
    assert len(codes) == len(set(codes))

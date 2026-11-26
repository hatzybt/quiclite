"""Freeze the week-1 contracts (task A-W1-11).

Every line of the contract-lock table in docs/spec/02-contracts.md is checked
here with inspect.signature. If one of these tests fails, do NOT edit the test:
the code changed a frozen signature. That needs an ADR and a message to every
caller (see docs/spec/FROZEN.md).
"""

from __future__ import annotations

import inspect

import pytest

from quiclite.core.ack_tracker import AckTracker
from quiclite.core.connection import Connection
from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.crypto.keys import derive_keys
from quiclite.core.interfaces import (
    AckResult,
    Closed,
    Config,
    HandshakeDone,
    SentPacket,
    StreamData,
)
from quiclite.core.recovery.loss import Recovery
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.frames import decode_frames, encode_frame
from quiclite.wire.header import decode_packet, encode_packet
from quiclite.wire.varint import decode_varint, encode_varint

# (class, method, parameter names without self) - exactly docs/spec/02-contracts.md
CONTRACT_LOCK = [
    (Connection, "__init__", ["is_client", "config", "rng", "now", "qlog"]),
    (Connection, "receive_datagram", ["data", "now"]),
    (Connection, "datagrams_to_send", ["now"]),
    (Connection, "handle_timeout", ["now"]),
    (Connection, "send", ["stream_id", "data", "fin"]),
    (Connection, "close", ["error_code", "reason"]),
    (StreamManager, "__init__", ["is_client", "config"]),
    (StreamManager, "write", ["stream_id", "data", "fin"]),
    (StreamManager, "pop_frames", ["max_bytes"]),
    (Recovery, "on_packet_sent", ["pn", "now", "size", "ack_eliciting", "frames"]),
    (Recovery, "on_ack_received", ["ack", "now"]),
    (Recovery, "on_timeout", ["now"]),
    (Recovery, "can_send", ["size"]),
    (Handshake, "__init__", ["is_client", "rng"]),
    (Handshake, "on_crypto", ["frame"]),
    (PacketKeys, "seal", ["header", "pn", "plaintext"]),
    (PacketKeys, "open", ["header", "pn", "ciphertext"]),
]


@pytest.mark.parametrize(
    ("cls", "method_name", "expected"),
    CONTRACT_LOCK,
    ids=[f"{cls.__name__}.{method}" for cls, method, _ in CONTRACT_LOCK],
)
def test_frozen_signature(
    cls: type[object], method_name: str, expected: list[str]
) -> None:
    """The real parameter names must equal the contract-lock table."""
    signature = inspect.signature(getattr(cls, method_name))
    actual = [name for name in signature.parameters if name != "self"]
    assert actual == expected


def test_public_names_are_importable() -> None:
    """Every frozen class and function can be imported (nothing was renamed)."""
    names = [
        Connection,
        StreamManager,
        Recovery,
        Handshake,
        PacketKeys,
        derive_keys,
        AckTracker,
        Config,
        SentPacket,
        AckResult,
        HandshakeDone,
        StreamData,
        Closed,
        encode_varint,
        decode_varint,
        encode_packet,
        decode_packet,
        encode_frame,
        decode_frames,
    ]
    for name in names:
        assert callable(name), f"{name!r} is not a class or function"

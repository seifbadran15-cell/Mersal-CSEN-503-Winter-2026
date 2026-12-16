"""
test_codec.py — CHAT/1 encode/decode rules (Protocol A).
Owner: Member 1          Run all tests with:  python -m pytest
"""
import pytest

from server.protocols.chat1_codec import Chat1Error, Frame, decode, encode


def test_round_trip_keeps_everything():
    frame = Frame("SEND", {"id": "abc123", "to": "u:omar", "ts": "1"}, "hello omar!")
    text = encode(frame)
    assert text == "CHAT/1 SEND\nid: abc123\nto: u:omar\nts: 1\nlen: 11\n\nhello omar!"
    back = decode(text)
    assert back.type == "SEND"
    assert back.headers == {"id": "abc123", "to": "u:omar", "ts": "1"}
    assert back.body == "hello omar!"


def test_len_counts_utf8_bytes_not_characters():
    text = encode(Frame("SEND", {"id": "abc123", "to": "u:omar"}, "مرحبا"))
    assert "len: 10" in text                 # 5 Arabic letters = 10 bytes
    assert decode(text).body == "مرحبا"


def test_emoji_and_newlines_in_body():
    body = "line 1\n\nline 3 🎉"
    assert decode(encode(Frame("SEND", {"id": "abc123", "to": "u:a"}, body))).body == body


def test_frame_without_body():
    assert decode("CHAT/1 PING\n\n").type == "PING"
    assert decode("CHAT/1 PING").type == "PING"


@pytest.mark.parametrize("text, code", [
    ("HELLO", "bad-start-line"),
    ("CHAT/2 SEND\nid: abcdef\nto: u:a\nlen: 1\n\nx", "bad-start-line"),
    ("CHAT/1 DANCE\n\n", "unknown-type"),
    ("CHAT/1 SEND\nno colon here\n\nx", "bad-header"),
    ("CHAT/1 SEND\nid: abcdef\nto: u:a\n\nhello", "missing-len"),
    ("CHAT/1 SEND\nid: abcdef\nto: u:a\nlen: 5\n\nمرحبا", "bad-length"),
    ("CHAT/1 SEND\nid: abcdef\nto: u:a\nlen: five\n\nhello", "bad-length"),
    ("CHAT/1 SEND\nto: u:a\nlen: 5\n\nhello", "missing-header"),
    ("CHAT/1 AUTH\n\n", "missing-header"),
])
def test_bad_frames_are_rejected_with_a_code(text, code):
    with pytest.raises(Chat1Error) as err:
        decode(text)
    assert err.value.code == code


def test_too_large_frame():
    with pytest.raises(Chat1Error) as err:
        decode("CHAT/1 SEND\nid: abcdef\nto: u:a\nlen: 9000\n\n" + "x" * 9000)
    assert err.value.code == "too-large"


def test_encode_refuses_line_breaks_in_headers():
    with pytest.raises(ValueError):
        encode(Frame("SEND", {"id": "a\nb", "to": "u:a"}, "x"))

import socket

import pytest

from relatepack import tokens


def test_counts_offline_and_round_trips(monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("token counting must not use the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    tokens.encoding.cache_clear()
    text = "[N412] PR:pr-412 café 日本 <|endoftext|>\n"
    encoding = tokens.encoding()
    assert encoding.decode(encoding.encode_ordinary(text)) == text
    assert tokens.count_tokens(text) == len(encoding.encode_ordinary(text))


def test_matches_ids_from_the_official_encoding():
    # Recorded from tiktoken.get_encoding("cl100k_base") 0.14.0.
    expected = [23015, 17574, 60, 5286, 28, 11531, 12901, 17458, 24, 370]
    assert tokens.encoding().encode_ordinary("[N412] hash=0123456789ab") == expected


def test_changed_vocabulary_is_rejected(monkeypatch):
    monkeypatch.setattr(tokens, "VOCAB_SHA256", "0" * 64)
    tokens.encoding.cache_clear()
    with pytest.raises(RuntimeError, match="does not match its expected hash"):
        tokens.encoding()
    monkeypatch.undo()
    tokens.encoding.cache_clear()

import socket

import pytest

from relatepack import tokens


def test_tokens_encoding_offline_and_hash_guard(monkeypatch, subtests):
    with subtests.test("matches official encoding"):
        expected = [23015, 17574, 60, 5286, 28, 11531, 12901, 17458, 24, 370]
        assert tokens.encoding().encode_ordinary("[N412] hash=0123456789ab") == expected

    with subtests.test("counts offline and round-trips"):

        def no_network(*args, **kwargs):
            raise AssertionError("token counting must not use the network")

        monkeypatch.setattr(socket.socket, "connect", no_network)
        tokens.encoding.cache_clear()
        text = "[N412] PR:pr-412 café 日本 <|endoftext|>\n"
        encoding = tokens.encoding()
        assert encoding.decode(encoding.encode_ordinary(text)) == text
        assert tokens.count_tokens(text) == len(encoding.encode_ordinary(text))
        monkeypatch.undo()

    with subtests.test("changed vocabulary rejected"):
        monkeypatch.setattr(tokens, "VOCAB_SHA256", "0" * 64)
        tokens.encoding.cache_clear()
        with pytest.raises(RuntimeError, match="does not match its expected hash"):
            tokens.encoding()
        monkeypatch.undo()
        tokens.encoding.cache_clear()

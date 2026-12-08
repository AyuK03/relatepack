"""Offline token counts for the packer's budget.

tiktoken downloads its vocabulary on first use, which would break offline runs, so the file is
bundled (vocab/, MIT licence) and checked against the hash tiktoken itself expects. Counts are
estimates for local models; benchmark figures use the model's own prompt_eval_count.
"""

import base64
import gzip
import hashlib
from functools import cache
from importlib.resources import files

import tiktoken

ENCODING = "cl100k_base"
VOCAB_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
# Copied from tiktoken_ext.openai_public.cl100k_base, which cannot be called offline.
_PATTERN = (
    r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+"
    r"| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s"
)


@cache
def encoding() -> tiktoken.Encoding:
    packed = files("relatepack").joinpath("vocab", f"{ENCODING}.tiktoken.gz").read_bytes()
    raw = gzip.decompress(packed)
    if hashlib.sha256(raw).hexdigest() != VOCAB_SHA256:
        raise RuntimeError(f"bundled {ENCODING} vocabulary does not match its expected hash")
    ranks = {}
    for line in raw.splitlines():
        token, rank = line.split()
        ranks[base64.b64decode(token)] = int(rank)
    return tiktoken.Encoding(ENCODING, pat_str=_PATTERN, mergeable_ranks=ranks, special_tokens={})


def count_tokens(text: str) -> int:
    """Return the number of tokens. Text that looks like a special token is counted as text."""
    return len(encoding().encode_ordinary(text))

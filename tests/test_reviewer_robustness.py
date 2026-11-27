"""Offline checks for reviewer-requested estimators and log decoding."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

from onchain_validation import decode_dart, topic_address
from reviewer_robustness import kaplan_meier_median


def _lognote_data(dart: int) -> str:
    selector = bytes.fromhex("76088703")
    args = [b"\0" * 32 for _ in range(6)]
    args[5] = (dart % (1 << 256)).to_bytes(32, "big")
    call = selector + b"".join(args)
    padded = call + b"\0" * ((32 - len(call) % 32) % 32)
    raw = (32).to_bytes(32, "big") + len(call).to_bytes(32, "big") + padded
    return "0x" + raw.hex()


def test_kaplan_meier_median_with_censoring():
    assert np.isclose(kaplan_meier_median(np.array([1, 2, 3, 4]),
                                         np.array([1, 0, 1, 1], dtype=bool)), 3)


def test_frob_dart_decoder_signed_values():
    assert decode_dart(_lognote_data(123)) == 123
    assert decode_dart(_lognote_data(-456)) == -456


def test_topic_address_padding():
    assert topic_address("0x1234") == "0x" + "0" * 60 + "1234"


if __name__ == "__main__":
    for name in sorted(n for n in globals() if n.startswith("test_")):
        globals()[name]()
        print(f"{name}: ok")

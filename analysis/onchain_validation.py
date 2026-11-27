#!/usr/bin/env python3
"""Validate a deterministic sample of reconstructed spells against Vat logs.

The source trace archive omits top-level calls.  Ethereum event logs do not:
this script queries complete Vat ``LogNote`` records over each reconstructed
opening-to-repayment block interval and compares the first positive and final
negative debt-change transaction with the stored lifecycle endpoints.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import time
import urllib.request

import numpy as np
import pandas as pd

VAT = "0x35d1b3f3d7966a1dfe207aa4514c12a259a0492b"
FROB = "0x76088703" + "0" * 56
ETH_A = "0x" + "4554482d41" + "0" * 54
DEFAULT_RPC = "https://rpc.mevblocker.io"


def rpc(url: str, method: str, params: list, attempts: int = 5):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params}).encode()
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url, data=payload,
                headers={"Content-Type": "application/json",
                         "User-Agent": "MakerDAO-replication/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response:
                answer = json.load(response)
            if answer.get("error"):
                raise RuntimeError(str(answer["error"]))
            return answer["result"]
        except Exception:
            if attempt + 1 == attempts:
                raise
            time.sleep(1.5 * (attempt + 1))


def decode_dart(data_hex: str) -> int:
    raw = bytes.fromhex(data_hex.removeprefix("0x"))
    if len(raw) < 64:
        raise ValueError("LogNote data is too short")
    offset = int.from_bytes(raw[:32], "big")
    length = int.from_bytes(raw[offset:offset + 32], "big")
    call = raw[offset + 32:offset + 32 + length]
    if call[:4].hex() != "76088703" or len(call) < 196:
        raise ValueError("Not a decodable frob call")
    unsigned = int.from_bytes(call[164:196], "big")
    return unsigned - (1 << 256) if unsigned >= (1 << 255) else unsigned


def topic_address(address: str) -> str:
    return "0x" + address.lower().removeprefix("0x").rjust(64, "0")


def get_receipt_block(url: str, tx_hash: str) -> int:
    receipt = rpc(url, "eth_getTransactionReceipt", [tx_hash])
    if receipt is None:
        raise ValueError(f"Missing receipt {tx_hash}")
    return int(receipt["blockNumber"], 16)


def get_frob_logs(url: str, urn: str, start: int, end: int) -> list[dict]:
    logs: list[dict] = []
    for first in range(start, end + 1, 9_500):
        last = min(first + 9_499, end)
        logs.extend(rpc(url, "eth_getLogs", [{
            "address": VAT,
            "fromBlock": hex(first),
            "toBlock": hex(last),
            "topics": [FROB, ETH_A, topic_address(urn)],
        }]))
    return logs


def select_sample(lifecycles: pd.DataFrame, per_quarter: int = 3) -> pd.DataFrame:
    selected = lifecycles[
        lifecycles.single_draw_clean.astype(str).str.lower().eq("true")
        & lifecycles.status.eq("repaid")
        & lifecycles.start_dai.ge(1)
        & lifecycles.duration_days.gt(0)
        & lifecycles.duration_days.le(14)
    ].copy()
    selected["start_dt"] = pd.to_datetime(selected.start_timestamp, utc=True)
    selected = selected[selected.start_dt.ge(pd.Timestamp("2020-01-01", tz="UTC"))]
    selected["quarter"] = selected.start_dt.dt.tz_convert(None).dt.to_period("Q")
    rows = []
    quantiles = np.linspace(.25, .75, per_quarter)
    for _, group in selected.groupby("quarter", sort=True):
        ordered = group.sort_values(["duration_days", "urn"]).reset_index(drop=True)
        indices = np.rint(quantiles * (len(ordered) - 1)).astype(int)
        rows.append(ordered.iloc[np.unique(indices)])
    return pd.concat(rows, ignore_index=True)


def validate_one(row: dict, url: str) -> dict:
    start_block = get_receipt_block(url, row["start_transaction_hash"])
    end_block = get_receipt_block(url, row["end_transaction_hash"])
    logs = get_frob_logs(url, row["urn"], start_block, end_block)
    changes = []
    for log in logs:
        dart = decode_dart(log["data"])
        if dart:
            changes.append({"block": int(log["blockNumber"], 16),
                            "log_index": int(log["logIndex"], 16),
                            "tx": log["transactionHash"].lower(), "dart": dart})
    changes.sort(key=lambda x: (x["block"], x["log_index"]))
    positive = [x for x in changes if x["dart"] > 0]
    negative = [x for x in changes if x["dart"] < 0]
    chain_start = positive[0]["tx"] if positive else None
    chain_end = negative[-1]["tx"] if negative else None
    recorded_start = row["start_transaction_hash"].lower()
    recorded_end = row["end_transaction_hash"].lower()
    return {
        "quarter": str(row["quarter"]), "urn": row["urn"],
        "recorded_duration_days": row["duration_days"],
        "recorded_start_tx": recorded_start, "onchain_start_tx": chain_start,
        "recorded_end_tx": recorded_end, "onchain_end_tx": chain_end,
        "opening_changed": chain_start != recorded_start,
        "repayment_changed": chain_end != recorded_end,
        "nonzero_frob_logs": len(changes),
        "positive_frob_logs": len(positive), "negative_frob_logs": len(negative),
        "start_block": start_block, "end_block": end_block,
        "validation_complete": bool(positive and negative),
    }


def run(lifecycles_path: Path, out_csv: Path, summary_json: Path,
        rpc_url: str, workers: int, per_quarter: int) -> None:
    lifecycles = pd.read_csv(lifecycles_path, low_memory=False)
    sample = select_sample(lifecycles, per_quarter)
    rows, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(validate_one, r._asdict(), rpc_url): r.urn
                      for r in sample.itertuples(index=False)}
        for future in as_completed(future_map):
            try:
                rows.append(future.result())
            except Exception as exc:
                failures.append({"urn": future_map[future], "error": repr(exc)})
    result = pd.DataFrame(rows).sort_values(["quarter", "urn"])
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out_csv, index=False)
    complete = result[result.validation_complete] if len(result) else result
    summary = {
        "sampling_rule": f"{per_quarter} deterministic duration quantiles per origination quarter among clean repaid spells <=14 days",
        "requested": len(sample), "validated": len(result), "failures": failures,
        "complete_endpoint_pairs": int(len(complete)),
        "opening_changed_count": int(complete.opening_changed.sum()) if len(complete) else 0,
        "repayment_changed_count": int(complete.repayment_changed.sum()) if len(complete) else 0,
        "opening_changed_pct": float(100 * complete.opening_changed.mean()) if len(complete) else None,
        "repayment_changed_pct": float(100 * complete.repayment_changed.mean()) if len(complete) else None,
        "scope": "Complete Vat logs within each reconstructed opening-to-repayment block interval; not a full-history urn replay.",
    }
    summary_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if failures:
        raise SystemExit("One or more validations failed; partial outputs were written")


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--lifecycles", type=Path, default=root / "data/processed/makerdao_eth_a_lifecycles.csv")
    parser.add_argument("--out", type=Path, default=root / "results/onchain_validation_sample.csv")
    parser.add_argument("--summary", type=Path, default=root / "results/onchain_validation_summary.json")
    parser.add_argument("--rpc-url", default=DEFAULT_RPC)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--per-quarter", type=int, default=3)
    args = parser.parse_args()
    run(args.lifecycles, args.out, args.summary, args.rpc_url, args.workers, args.per_quarter)


if __name__ == "__main__":
    main()

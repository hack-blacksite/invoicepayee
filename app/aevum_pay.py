#!/usr/bin/env python3
"""InvoicePayee client + offline mirror for QDay Aevum Testnet.

Stdlib only. Three jobs:
  1. Read-only JSON-RPC against Aevum Testnet (chain 44005): chain id,
     block number, tUSD8 decimals/symbol/balanceOf via eth_call.
  2. ABI calldata builders for approve / createInvoice / payInvoice and
     for deploying InvoicePayee (bytecode + constructor arg), so any
     wallet (MetaMask, Remix, cast) can send the exact transactions.
  3. An offline mirror of the contract rules (exact amount, payee-name
     confirmation, expiry, pay-once, cancel) so the full payment flow
     can be demoed and tested without a wallet or funds.

No private keys are read, stored or needed by this script. Sending
transactions is done by the user's own wallet.
"""
import argparse
import json
import sys
import time
import urllib.request

RPC_URL = "https://rpc-test.qday.info"
CHAIN_ID = 44005
TUSD8 = "0x456569838f1d43009A91ebA4263147Afd7233483"  # 6 decimals, per official docs
TUSD8_DECIMALS = 6
EXPLORER = "https://explorer-test.qday.info"

# ---------------------------------------------------------------- keccak-256
# Pure-Python Keccak-f[1600] (original Keccak padding 0x01, not SHA3's 0x06).
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
       0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
       0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
       0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
       0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
       0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
        [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_MASK = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(state):
    for rc in _RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20]
             for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(state[x + 5 * y], _ROT[x][y])
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = b[x + 5 * y] ^ ((~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y])
        state[0] ^= rc
    return state


def keccak256(data: bytes) -> bytes:
    rate = 136  # 1088 bits for 256-bit output
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)
    state = [0] * 25
    for off in range(0, len(padded), rate):
        block = padded[off:off + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], "little")
        _keccak_f(state)
    out = b"".join(state[i].to_bytes(8, "little") for i in range(4))
    return out[:32]


def selector(signature: str) -> bytes:
    return keccak256(signature.encode())[:4]


def normalize_name(name: str) -> str:
    """Confirmation-of-Payee name normalization: trim, collapse spaces, lower."""
    return " ".join(name.strip().lower().split())


def name_hash(name: str) -> bytes:
    return keccak256(normalize_name(name).encode())


def to_base_units(amount_tusd8: str) -> int:
    """'12.50' -> 12500000 (6 decimals). Rejects >6 decimal places."""
    s = amount_tusd8.strip()
    if s.startswith("-"):
        raise ValueError("amount must be positive")
    whole, dot, frac = s.partition(".")
    if not whole.isdigit() or (dot and not frac.isdigit()):
        raise ValueError(f"bad amount: {amount_tusd8!r}")
    if len(frac) > TUSD8_DECIMALS:
        raise ValueError("tUSD8 has 6 decimals; amount is too precise")
    units = int(whole) * 10 ** TUSD8_DECIMALS + int(frac.ljust(TUSD8_DECIMALS, "0") or 0)
    if units == 0:
        raise ValueError("amount must be > 0")
    return units


def from_base_units(units: int) -> str:
    whole, frac = divmod(units, 10 ** TUSD8_DECIMALS)
    return f"{whole}.{frac:06d}".rstrip("0").rstrip(".") or "0"


# ---------------------------------------------------------------- ABI encode
def _word(value: int) -> bytes:
    if not 0 <= value < 2 ** 256:
        raise ValueError("word out of range")
    return value.to_bytes(32, "big")


def _addr_word(address: str) -> bytes:
    a = address.lower().removeprefix("0x")
    if len(a) != 40 or any(ch not in "0123456789abcdef" for ch in a):
        raise ValueError(f"bad address: {address!r}")
    return bytes(12) + bytes.fromhex(a)


def _bytes32_word(value: bytes) -> bytes:
    if len(value) != 32:
        raise ValueError("bytes32 must be 32 bytes")
    return value


def calldata_approve(spender: str, amount_units: int) -> str:
    data = selector("approve(address,uint256)") + _addr_word(spender) + _word(amount_units)
    return "0x" + data.hex()


def calldata_create_invoice(amount_units: int, expiry: int, payee_name: str, memo: str) -> str:
    data = (selector("createInvoice(uint256,uint64,bytes32,bytes32)")
            + _word(amount_units) + _word(expiry)
            + _bytes32_word(name_hash(payee_name))
            + _bytes32_word(keccak256(memo.encode())))
    return "0x" + data.hex()


def calldata_pay_invoice(invoice_id: int, payee_name: str) -> str:
    data = (selector("payInvoice(uint256,bytes32)")
            + _word(invoice_id) + _bytes32_word(name_hash(payee_name)))
    return "0x" + data.hex()


def deploy_data(bytecode_hex: str, token: str = TUSD8) -> str:
    """Contract creation data: bytecode ++ ABI-encoded constructor arg."""
    bc = bytecode_hex.removeprefix("0x")
    return "0x" + bc + _addr_word(token).hex()


# ---------------------------------------------------------------- JSON-RPC (read-only)
def rpc(method, params, url=RPC_URL, timeout=20, retries=4):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=body, headers={
            "content-type": "application/json", "user-agent": "invoicepayee/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                out = json.loads(resp.read())
            break
        except Exception as exc:  # transient RPC drops/403s: back off and retry
            last = exc
            time.sleep(1.5 * (attempt + 1))
    else:
        raise RuntimeError(f"RPC {method} failed after {retries} tries: {last}")
    if "error" in out:
        raise RuntimeError(f"RPC error: {out['error']}")
    return out["result"]


def eth_call(to: str, data_hex: str) -> str:
    return rpc("eth_call", [{"to": to, "data": data_hex}, "latest"])


def live_check(address: str | None = None) -> dict:
    chain_id = int(rpc("eth_chainId", []), 16)
    block = int(rpc("eth_blockNumber", []), 16)
    decimals = int(eth_call(TUSD8, "0x" + selector("decimals()").hex()), 16)
    result = {"rpc": RPC_URL, "chain_id": chain_id, "expected_chain_id": CHAIN_ID,
              "block_number": block, "tusd8": TUSD8, "tusd8_decimals": decimals}
    if address:
        data = "0x" + (selector("balanceOf(address)") + _addr_word(address)).hex()
        result["balance_tusd8"] = from_base_units(int(eth_call(TUSD8, data), 16))
        result["address"] = address
    return result


# ---------------------------------------------------------------- offline mirror
class PaymentError(Exception):
    pass


class InvoiceBook:
    """Mirror of InvoicePayee.sol rules over a fake tUSD8 ledger (demo/tests)."""

    def __init__(self):
        self.balances = {}     # address -> base units
        self.allowances = {}   # (owner, spender) -> base units
        self.invoices = {}
        self._next = 1
        self.contract = "InvoicePayee(contract)"

    def fund(self, address, units):
        self.balances[address] = self.balances.get(address, 0) + units

    def approve(self, owner, units):
        self.allowances[(owner, self.contract)] = units

    def create_invoice(self, payee, amount_units, expiry, payee_name, memo, now=None):
        now = int(time.time()) if now is None else now
        if amount_units <= 0:
            raise PaymentError("ZeroAmount")
        if expiry <= now:
            raise PaymentError("ExpiryInPast")
        if not normalize_name(payee_name):
            raise PaymentError("EmptyNameHash")
        iid = self._next
        self._next += 1
        self.invoices[iid] = {
            "payee": payee, "amount": amount_units, "expiry": expiry,
            "name_hash": name_hash(payee_name), "memo_hash": keccak256(memo.encode()),
            "paid": False, "cancelled": False, "payer": None}
        return iid

    def pay_invoice(self, payer, iid, expected_payee_name, now=None):
        now = int(time.time()) if now is None else now
        inv = self.invoices.get(iid)
        if inv is None:
            raise PaymentError("InvoiceNotFound")
        if inv["paid"]:
            raise PaymentError("AlreadyPaid")
        if inv["cancelled"]:
            raise PaymentError("AlreadyCancelled")
        if now > inv["expiry"]:
            raise PaymentError("InvoiceExpired")
        if name_hash(expected_payee_name) != inv["name_hash"]:
            raise PaymentError("PayeeNameMismatch")
        if self.allowances.get((payer, self.contract), 0) < inv["amount"]:
            raise PaymentError("InsufficientAllowance")
        if self.balances.get(payer, 0) < inv["amount"]:
            raise PaymentError("InsufficientBalance")
        inv["paid"] = True
        inv["payer"] = payer
        self.allowances[(payer, self.contract)] -= inv["amount"]
        self.balances[payer] -= inv["amount"]
        self.balances[inv["payee"]] = self.balances.get(inv["payee"], 0) + inv["amount"]
        return inv

    def cancel_invoice(self, caller, iid):
        inv = self.invoices.get(iid)
        if inv is None:
            raise PaymentError("InvoiceNotFound")
        if caller != inv["payee"]:
            raise PaymentError("NotPayee")
        if inv["paid"]:
            raise PaymentError("AlreadyPaid")
        if inv["cancelled"]:
            raise PaymentError("AlreadyCancelled")
        inv["cancelled"] = True
        return inv


def demo() -> int:
    print("=== InvoicePayee offline demo (mirror of the Solidity rules) ===")
    book = InvoiceBook()
    merchant, buyer = "merchant-wallet", "buyer-wallet"
    book.fund(buyer, to_base_units("20"))
    expiry = int(time.time()) + 3600
    iid = book.create_invoice(merchant, to_base_units("12.50"), expiry,
                              "Acme Logistics SA", "Invoice INV-2026-001: freight service")
    print(f"1. Merchant creates invoice #{iid}: 12.5 tUSD8, payee name 'Acme Logistics SA'")
    try:
        book.pay_invoice(buyer, iid, "Acme Logistic SA")  # typo = wrong payee
        print("   ERROR: wrong-name payment went through")
        return 1
    except PaymentError as e:
        print(f"2. Payer confirms a WRONG payee name -> rejected ({e}). No funds move.")
    book.approve(buyer, to_base_units("12.50"))
    inv = book.pay_invoice(buyer, iid, "  acme   logistics sa ")
    print(f"3. Payer confirms the correct name (case/spacing normalized) and approves "
          f"exactly 12.5 tUSD8 -> paid. Merchant balance: "
          f"{from_base_units(book.balances[merchant])} tUSD8, buyer: "
          f"{from_base_units(book.balances[buyer])} tUSD8.")
    try:
        book.pay_invoice(buyer, iid, "Acme Logistics SA")
        print("   ERROR: double payment went through")
        return 1
    except PaymentError as e:
        print(f"4. Paying the same invoice again -> rejected ({e}).")
    print("Demo OK: exact amount, Confirmation of Payee, pay-once.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="offline end-to-end demo of the payment flow")
    live = sub.add_parser("live", help="read-only check against Aevum Testnet RPC")
    live.add_argument("--address", help="optional wallet address to read tUSD8 balance of")
    c = sub.add_parser("calldata", help="print calldata for a wallet to send")
    c.add_argument("action", choices=["approve", "create", "pay"])
    c.add_argument("--contract", help="deployed InvoicePayee address (approve spender)")
    c.add_argument("--amount", help="amount in tUSD8, e.g. 12.50")
    c.add_argument("--name", help="payee display name (Confirmation of Payee)")
    c.add_argument("--memo", default="", help="invoice memo/document text (create)")
    c.add_argument("--expiry-hours", type=float, default=24, help="invoice lifetime (create)")
    c.add_argument("--invoice-id", type=int, help="invoice id (pay)")
    args = p.parse_args(argv)

    if args.cmd == "demo":
        return demo()
    if args.cmd == "live":
        print(json.dumps(live_check(args.address), indent=2))
        return 0
    if args.action == "approve":
        print(calldata_approve(args.contract, to_base_units(args.amount)))
    elif args.action == "create":
        expiry = int(time.time() + args.expiry_hours * 3600)
        print(calldata_create_invoice(to_base_units(args.amount), expiry, args.name, args.memo))
        print(f"# expiry unix: {expiry}", file=sys.stderr)
    else:
        print(calldata_pay_invoice(args.invoice_id, args.name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

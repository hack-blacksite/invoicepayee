# InvoicePayee — Invoice Payments with Confirmation of Payee on Aevum

**Aevum Builder Challenge #1** (QDay × DoraHacks) · Tracks: *Invoice Payments* + *Confirmation of Payee*

One complete stablecoin payment flow on QDay Aevum Testnet: a payee issues an
invoice for an **exact** tUSD8 amount bound to a **payee-name hash**; the payer
can only settle it by confirming that name, for the exact amount, before
expiry, exactly once. Funds move payer → payee directly (`transferFrom`); the
contract never custodies tokens. This kills the classic invoice-fraud /
wrong-account payment: a typo'd or substituted payee name simply cannot be paid.

## What the challenge asks for (official sources)

DoraHacks challenge page — https://dorahacks.io/hackathon/qday/detail :

> "Builders are challenged to ship practical stablecoin payment related
> applications on the Aevum testnet (the official testnet for QDay.io) using
> tUSD8. Participants deliver one end-to-end flow - including a smart contract,
> a simple interface or script, verified source code, and a short demo."

> Submission package: "**Open Source Codebase:** A public GitHub repository
> link… **Aevum Blockchain Integration:** Evidence that your application
> utilizes the QDay infrastructure… **Live Deployment:** A functional demo,
> prototype interface, or access to the packaged Docker image… **Project
> Documentation:** A brief overview explaining the problem your application
> solves, its system architecture, the core workflows, and a list of
> technologies used."

> "**11 Dec, 16:00 HKT (08:00 UTC)**: Submissions close" · Prizes: "$1,500
> paid in USDT: 1st $800, 2nd $500, 3rd $200" · "Solo developers or teams of
> 2 to 4 members" · "All smart contracts must run on the Aevum testnet with
> test tokens only".

QDay challenge page — https://qday.io/builder-challenge :

> "ship one working payment flow with the test stablecoin tUSD8" ·
> "All settlement and transaction traffic must happen on QDay Aevum Testnet." ·
> "tUSD8 is an ERC-20 with 6 decimals on Aevum Testnet at
> `0x456569838f1d43009A91ebA4263147Afd7233483`."

Official starter-kit docs — https://aevum-starter-kit.vercel.app/docs :
chain ID `44005`, RPC `https://rpc-test.qday.info`, explorer
`explorer-test.qday.info`, EVM version **Shanghai**, faucet at
`faucet.qday.info` (tQDAY for gas + tUSD8), "Contract verification on the
explorer isn't working yet… Put your contract addresses and a link to the
exact commit in your README and submission instead."

## How this project complies

| Requirement | This repo |
|---|---|
| Smart contract on Aevum Testnet | `contracts/InvoicePayee.sol` (Solidity 0.8.26, Shanghai EVM), constructor takes the official tUSD8 address; compiled artifact in `build/InvoicePayee.json` |
| One end-to-end payment flow | create invoice → confirm payee name → approve exact amount → pay → `InvoicePaid` receipt event; cancel + expiry paths included |
| Simple interface or script | `app/aevum_pay.py` (Python 3 stdlib only): offline demo, read-only live RPC check, and ABI calldata builders for any wallet |
| Live deployment / Docker | `Dockerfile` runs the demo; on-chain deployment steps below (needs the builder's own test wallet + faucet funds) |
| Open source | MIT `LICENSE`, no third-party code copied; stdlib only |
| Documentation | This README: problem, architecture, workflow, technologies, reproduction steps |

Safety design (judging: *Safety, trust and controls*): exact-amount-only
settlement (no partial/over-pay, no 1-wei front-running of an order),
Confirmation-of-Payee name hash, expiry, pay-once, payee-only cancel,
checks-effects-interactions + reentrancy lock, no custody, no admin keys,
custom errors, memo hash for auditability against the off-chain invoice.

## Architecture

```
payee ──createInvoice(amount, expiry, nameHash, memoHash)──▶ InvoicePayee (Aevum 44005)
payer ──approve(InvoicePayee, exact amount)────────────────▶ tUSD8 0x4565…3483
payer ──payInvoice(id, expectedNameHash)───────────────────▶ InvoicePayee
                                   └─ transferFrom(payer → payee, exact amount)
                                   └─ emit InvoicePaid(id, payer, payee, amount)  ← receipt
app/aevum_pay.py ── eth_call (read-only) ──▶ https://rpc-test.qday.info
                 └─ calldata builders + offline rule mirror for demo/tests
```

Technologies: Solidity 0.8.26 (Shanghai), ERC-20 tUSD8 (6 decimals),
Python 3 standard library (pure-Python Keccak-256 + ABI encoding, verified
against known ERC-20 selectors), JSON-RPC over HTTPS, Docker.

## Run it (no wallet, no funds, no installs)

```bash
python3 app/aevum_pay.py demo        # offline end-to-end flow
python3 -m unittest discover -s tests -v
python3 app/aevum_pay.py live        # read-only check vs Aevum Testnet RPC
docker build -t invoicepayee . && docker run --rm invoicepayee
```

Verified output (2026-12-10):

```
=== InvoicePayee offline demo (mirror of the Solidity rules) ===
1. Merchant creates invoice #1: 12.5 tUSD8, payee name 'Acme Logistics SA'
2. Payer confirms a WRONG payee name -> rejected (PayeeNameMismatch). No funds move.
3. Payer confirms the correct name (case/spacing normalized) and approves exactly 12.5 tUSD8 -> paid. Merchant balance: 12.5 tUSD8, buyer: 7.5 tUSD8.
4. Paying the same invoice again -> rejected (AlreadyPaid).
Demo OK: exact amount, Confirmation of Payee, pay-once.

Ran 18 tests in 0.026s
OK

{
  "rpc": "https://rpc-test.qday.info",
  "chain_id": 44005,
  "expected_chain_id": 44005,
  "block_number": 5352261,
  "tusd8": "0x456569838f1d43009A91ebA4263147Afd7233483",
  "tusd8_decimals": 6
}
```

The 18 tests cover: Keccak-256 vectors + known ERC-20 selectors
(`transfer` `a9059cbb`, `approve` `095ea7b3`, `decimals` `313ce567`),
6-decimal amount parsing/rejection, calldata shape and shared name hash,
happy-path exact settlement, wrong-name rejection with no funds moving,
double-pay, expiry, insufficient allowance/balance, cancel rules,
create-invoice validation, unknown invoice.

Recompile the contract (optional; artifact already in `build/`):

```bash
npm install solc@0.8.26 && node scripts/compile.js
# compiled InvoicePayee: 2609 bytes bytecode, solc 0.8.26+commit.8a97fa7a.Emscripten.clang, evm shanghai
```

## Deploy + settle on Aevum Testnet (builder's wallet, ~10 minutes)

Only the builder's own test wallet can sign; this repo never touches keys.

1. Add Aevum Testnet to MetaMask: chain ID `44005`, RPC
   `https://rpc-test.qday.info`, symbol `tQDAY`, explorer
   `https://explorer-test.qday.info`.
2. Claim test funds at https://faucet.qday.info (tQDAY for gas + tUSD8).
   Official docs: "1 tQDAY is plenty: deploying costs well under 0.01 tQDAY."
3. Deploy `InvoicePayee` with constructor arg
   `0x456569838f1d43009A91ebA4263147Afd7233483` — via Remix (paste
   `contracts/InvoicePayee.sol`, compiler 0.8.26, EVM Shanghai, Injected
   Provider) or Foundry/cast using `build/InvoicePayee.json` bytecode.
   Record the contract address + deploy tx hash here and in the submission.
4. Create an invoice (payee wallet):
   `python3 app/aevum_pay.py calldata create --amount 1 --name "<Payee Name>" --memo "INV-1"`
   → send that calldata to the contract address.
5. Pay it (payer wallet): first approve tUSD8 —
   `python3 app/aevum_pay.py calldata approve --contract <InvoicePayee> --amount 1`
   → send to the tUSD8 address; then
   `python3 app/aevum_pay.py calldata pay --invoice-id 1 --name "<Payee Name>"`
   → send to the contract. The `InvoicePaid` event + tx hash on
   explorer-test.qday.info are the on-chain evidence for the judges.

**On-chain evidence:** _pending deployment with the builder's wallet_
(contract address, deploy tx, create/pay tx hashes to be pasted here).

## Submit on DoraHacks (before 11 Dec 2026, 08:00 UTC)

1. Push this folder to a **public** GitHub repository (MIT license included);
   check it opens in a logged-out browser and contains no keys/`.env`.
2. After step 3–5 above, paste contract address + tx hashes into the
   "On-chain evidence" line above and push again.
3. On https://dorahacks.io/hackathon/qday submit the project with: repo URL,
   this README as documentation, contract address + explorer links, and the
   demo command (`python3 app/aevum_pay.py demo`) / Docker image.
4. Top 5 present a 3–5 minute live demo on 15 Dec 2026, 06:00 UTC — script:
   create invoice → wrong name rejected → correct name pays exact amount →
   show `InvoicePaid` on the explorer.

## Status (12 Dec 2026)

- The DoraHacks submission deadline stated above (11 Dec 2026, 08:00 UTC) has passed. This repository does not claim a submission or an on-chain deployment: the on-chain evidence section above is still pending, and no contract address or transaction hash is recorded here yet.
- `.github/workflows/ci.yml` runs the unit tests and the offline demo on every push and pull request to `main`.
- No keys, tokens or `.env` files are stored in this repository; signing always happens in the builder's own wallet.

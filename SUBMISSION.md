# DoraHacks submission draft — Aevum Builder Challenge #1

Deadline: **11 Dec 2026, 08:00 UTC** (= 03:00 Panama, 16:00 HKT).
Submit at: https://dorahacks.io/hackathon/qday

## Project name
InvoicePayee — Invoice Payments with Confirmation of Payee on Aevum

## One-liner
Exact-amount tUSD8 invoices that can only be settled by confirming the
payee's name — wrong-name payments are impossible on-chain.

## Description (paste into the form)
InvoicePayee is one complete stablecoin payment flow on QDay Aevum Testnet
(chain 44005) using the official test stablecoin tUSD8
(0x456569838f1d43009A91ebA4263147Afd7233483, 6 decimals), covering the
Invoice Payments and Confirmation of Payee tracks.

Problem: invoice fraud and wrong-account payments — a payer sends the right
amount to the wrong name/address and the money is gone.

Flow: the payee creates an invoice for an exact tUSD8 amount bound to a
payee-name hash and a memo hash of the off-chain invoice document. The payer
approves exactly that amount and settles by confirming the payee name;
the contract pulls funds payer → payee via transferFrom (never custodies),
marks the invoice paid exactly once, and emits InvoicePaid as the receipt.
Wrong name, expired, cancelled or already-paid invoices revert with custom
errors; only the payee can cancel an unpaid invoice.

Deliverables: Solidity contract (0.8.26, Shanghai EVM) with compiled
artifact; Python stdlib script (offline demo, read-only live RPC check,
ABI calldata builders for any wallet); Dockerfile; 18 passing tests;
MIT license.

## Links to fill in before submitting
- Public GitHub repository: <PENDING — push this folder, verify logged-out>
- Contract address on Aevum Testnet: <PENDING — deploy with builder wallet>
- Deploy / create-invoice / pay tx hashes (explorer-test.qday.info): <PENDING>
- Demo: `python3 app/aevum_pay.py demo` (or Docker image from Dockerfile)

## Checklist (official starter-kit "Before you submit")
- [ ] Submitted before 11 Dec 2026 08:00 UTC (submit early; portal slows down)
- [ ] Repo public, opens logged-out, no private keys / .env in history
- [ ] A stranger can run it from the README
- [ ] Contract + payments on Aevum testnet (44005), not another network
- [ ] Contract address + tx hashes in README and submission
- [ ] Open-source license (MIT) present
- [ ] Every team member listed and registered (solo entry is allowed)

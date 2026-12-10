#!/usr/bin/env python3
"""Tests for app/aevum_pay.py — stdlib unittest, no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import aevum_pay as ap  # noqa: E402


class TestKeccak(unittest.TestCase):
    def test_empty_vector(self):
        self.assertEqual(
            ap.keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")

    def test_hello_world_vector(self):
        self.assertEqual(
            ap.keccak256(b"hello world").hex(),
            "47173285a8d7341e5e972fc677286384f802f8ef42a5ec5f03bbfa254cb01fad")

    def test_known_selectors(self):
        # Well-known ERC-20 selectors; if keccak were wrong these would differ.
        self.assertEqual(ap.selector("transfer(address,uint256)").hex(), "a9059cbb")
        self.assertEqual(ap.selector("approve(address,uint256)").hex(), "095ea7b3")
        self.assertEqual(ap.selector("decimals()").hex(), "313ce567")
        self.assertEqual(ap.selector("balanceOf(address)").hex(), "70a08231")


class TestAmounts(unittest.TestCase):
    def test_to_base_units(self):
        self.assertEqual(ap.to_base_units("1"), 1_000_000)
        self.assertEqual(ap.to_base_units("12.50"), 12_500_000)
        self.assertEqual(ap.to_base_units("0.000001"), 1)

    def test_rejects_bad_amounts(self):
        for bad in ["0", "-1", "1.0000001", "abc", "1.2.3", ""]:
            with self.assertRaises(ValueError, msg=bad):
                ap.to_base_units(bad)

    def test_round_trip(self):
        for s in ["1", "12.5", "0.000001", "100"]:
            self.assertEqual(ap.from_base_units(ap.to_base_units(s)), s)


class TestCalldata(unittest.TestCase):
    def test_approve_shape(self):
        data = ap.calldata_approve(ap.TUSD8, 12_500_000)
        self.assertTrue(data.startswith("0x095ea7b3"))
        self.assertEqual(len(data), 2 + (4 + 32 + 32) * 2)
        self.assertTrue(data.endswith(format(12_500_000, "064x")))

    def test_create_and_pay_share_name_hash(self):
        create = ap.calldata_create_invoice(1_000_000, 2_000_000_000,
                                            "Acme Logistics SA", "INV-1")
        pay = ap.calldata_pay_invoice(1, "  acme   LOGISTICS sa")
        name_word = ap.name_hash("Acme Logistics SA").hex()
        self.assertIn(name_word, create)
        self.assertTrue(pay.endswith(name_word))

    def test_deploy_data_appends_token(self):
        data = ap.deploy_data("0x6000")
        self.assertTrue(data.startswith("0x6000"))
        self.assertTrue(data.lower().endswith(ap.TUSD8.lower().removeprefix("0x")))

    def test_bad_address_rejected(self):
        with self.assertRaises(ValueError):
            ap.calldata_approve("0x123", 1)


class TestInvoiceFlow(unittest.TestCase):
    def setUp(self):
        self.book = ap.InvoiceBook()
        self.book.fund("buyer", ap.to_base_units("20"))
        self.now = 1_800_000_000
        self.iid = self.book.create_invoice(
            "merchant", ap.to_base_units("12.50"), self.now + 3600,
            "Acme Logistics SA", "INV-2026-001", now=self.now)

    def test_happy_path_exact_amount(self):
        self.book.approve("buyer", ap.to_base_units("12.50"))
        inv = self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA", now=self.now)
        self.assertTrue(inv["paid"])
        self.assertEqual(self.book.balances["merchant"], 12_500_000)
        self.assertEqual(self.book.balances["buyer"], 7_500_000)

    def test_wrong_payee_name_rejected_no_funds_move(self):
        self.book.approve("buyer", ap.to_base_units("12.50"))
        with self.assertRaisesRegex(ap.PaymentError, "PayeeNameMismatch"):
            self.book.pay_invoice("buyer", self.iid, "Acme Logistic SA", now=self.now)
        self.assertEqual(self.book.balances["buyer"], 20_000_000)

    def test_double_pay_rejected(self):
        self.book.approve("buyer", ap.to_base_units("25"))
        self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA", now=self.now)
        with self.assertRaisesRegex(ap.PaymentError, "AlreadyPaid"):
            self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA", now=self.now)

    def test_expired_rejected(self):
        self.book.approve("buyer", ap.to_base_units("12.50"))
        with self.assertRaisesRegex(ap.PaymentError, "InvoiceExpired"):
            self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA",
                                  now=self.now + 3601)

    def test_insufficient_allowance_and_balance(self):
        with self.assertRaisesRegex(ap.PaymentError, "InsufficientAllowance"):
            self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA", now=self.now)
        poor = ap.InvoiceBook()
        poor.fund("buyer", 1)
        iid = poor.create_invoice("m", 1_000_000, self.now + 60, "M", "", now=self.now)
        poor.approve("buyer", 1_000_000)
        with self.assertRaisesRegex(ap.PaymentError, "InsufficientBalance"):
            poor.pay_invoice("buyer", iid, "M", now=self.now)

    def test_cancel_rules(self):
        with self.assertRaisesRegex(ap.PaymentError, "NotPayee"):
            self.book.cancel_invoice("buyer", self.iid)
        self.book.cancel_invoice("merchant", self.iid)
        self.book.approve("buyer", ap.to_base_units("12.50"))
        with self.assertRaisesRegex(ap.PaymentError, "AlreadyCancelled"):
            self.book.pay_invoice("buyer", self.iid, "Acme Logistics SA", now=self.now)

    def test_create_validation(self):
        with self.assertRaisesRegex(ap.PaymentError, "ZeroAmount"):
            self.book.create_invoice("m", 0, self.now + 60, "M", "", now=self.now)
        with self.assertRaisesRegex(ap.PaymentError, "ExpiryInPast"):
            self.book.create_invoice("m", 1, self.now - 1, "M", "", now=self.now)
        with self.assertRaisesRegex(ap.PaymentError, "EmptyNameHash"):
            self.book.create_invoice("m", 1, self.now + 60, "   ", "", now=self.now)

    def test_unknown_invoice(self):
        with self.assertRaisesRegex(ap.PaymentError, "InvoiceNotFound"):
            self.book.pay_invoice("buyer", 999, "X", now=self.now)


if __name__ == "__main__":
    unittest.main(verbosity=2)

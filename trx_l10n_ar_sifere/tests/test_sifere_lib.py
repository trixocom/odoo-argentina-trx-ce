# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
from datetime import date

from odoo.tests import BaseCase, tagged

from ..lib import sifere


@tagged("post_install", "-at_install", "trx_l10n_ar_sifere")
class TestSifereLib(BaseCase):

    def test_format_amount(self):
        self.assertEqual(sifere.format_amount(1234.5), "00001234,50")
        self.assertEqual(sifere.format_amount(0.01), "00000000,01")
        self.assertEqual(sifere.format_amount(99999999.99), "99999999,99")
        self.assertEqual(sifere.format_amount(-1234.5), "-0001234,50")
        self.assertEqual(sifere.format_amount(-9999999.99), "-9999999,99")
        self.assertEqual(sifere.format_amount(2.675), "00000002,68")
        with self.assertRaises(ValueError):
            sifere.format_amount(100000000.00)
        with self.assertRaises(ValueError):
            sifere.format_amount(-10000000.00)

    def test_format_cuit(self):
        self.assertEqual(sifere.format_cuit("30714295698"), "30-71429569-8")
        self.assertEqual(sifere.format_cuit("30-71429569-8"), "30-71429569-8")
        with self.assertRaises(ValueError):
            sifere.format_cuit("3071429569")

    def test_is_valid_cuit(self):
        self.assertTrue(sifere.is_valid_cuit("30714295698"))
        self.assertTrue(sifere.is_valid_cuit("30-12345678-1"))
        self.assertTrue(sifere.is_valid_cuit("20219464100"))
        self.assertFalse(sifere.is_valid_cuit("30714295697"))
        self.assertFalse(sifere.is_valid_cuit("3071429569"))
        self.assertFalse(sifere.is_valid_cuit(None))

    def test_split_document_number(self):
        self.assertEqual(sifere.split_document_number("00005-00001234"), (5, 1234))
        self.assertEqual(sifere.split_document_number("0001-00000001"), (1, 1))
        self.assertEqual(sifere.split_document_number("10001-00000001"), (10001, 1))
        for bad in ("", None, "123", "A-B", "1-2-3"):
            with self.assertRaises(ValueError):
                sifere.split_document_number(bad)

    def test_voucher_type_and_letter(self):
        self.assertEqual(sifere.voucher_type("1", "invoice", False), "F")
        self.assertEqual(sifere.voucher_type("2", "debit_note", False), "D")
        self.assertEqual(sifere.voucher_type("3", "credit_note", True), "C")
        self.assertEqual(sifere.voucher_type("4", "invoice", False), "R")
        self.assertEqual(sifere.voucher_type("81", "invoice", False), "F")
        self.assertEqual(sifere.voucher_type(None, None, True), "C")
        self.assertEqual(sifere.voucher_type(None, None, False), "O")
        self.assertEqual(sifere.voucher_letter("A", "F"), "A")
        self.assertEqual(sifere.voucher_letter("m", "F"), "M")
        self.assertEqual(sifere.voucher_letter("X", "F"), " ")
        self.assertEqual(sifere.voucher_letter("", "F"), " ")
        self.assertEqual(sifere.voucher_letter("A", "O"), " ")

    def test_jurisdiction_maps(self):
        self.assertEqual(len(sifere.STATE_CODE_TO_SIFERE), 24)
        self.assertEqual(
            sorted(sifere.STATE_CODE_TO_SIFERE.values()), ["%d" % c for c in range(901, 925)]
        )
        # Cada grupo del plan l10n_ar apunta a una provincia distinta.
        self.assertEqual(len(set(sifere.TAX_GROUP_SUFFIX_TO_STATE_CODE.values())), 24)
        self.assertEqual(sifere.state_code_from_tax_group_xmlid("account.1_tax_group_percepcion_iibb_ha"), "H")
        self.assertEqual(sifere.state_code_from_tax_group_xmlid("account.12_tax_group_percepcion_iibb_caba"), "C")
        self.assertIsNone(sifere.state_code_from_tax_group_xmlid("account.1_tax_group_withholding_iibb_ba"))
        self.assertIsNone(sifere.state_code_from_tax_group_xmlid(None))

    def test_build_record(self):
        rec = sifere.build_percepcion_record("906", "30714295698", date(2026, 12, 3), 5, 1234, "F", "A", 1500.75)
        self.assertEqual(rec, "90630-71429569-803/12/2026000500001234FA00001500,75")
        self.assertEqual(len(rec), sifere.RECORD_LENGTH)
        # Posiciones del diseño de registro.
        self.assertEqual(rec[0:3], "906")
        self.assertEqual(rec[3:16], "30-71429569-8")
        self.assertEqual(rec[16:26], "03/12/2026")
        self.assertEqual(rec[26:30], "0005")
        self.assertEqual(rec[30:38], "00001234")
        self.assertEqual(rec[38], "F")
        self.assertEqual(rec[39], "A")
        self.assertEqual(rec[40:51], "00001500,75")

        nc = sifere.build_percepcion_record("902", "30714295698", date(2026, 12, 3), 5, 7, "C", "A", -10)
        self.assertEqual(nc[38:], "CA-0000010,00")
        self.assertEqual(len(nc), sifere.RECORD_LENGTH)

    def test_build_record_validations(self):
        ok = ("906", "30714295698", date(2026, 12, 3), 5, 1, "F", "A", 1.0)
        bad_cases = [
            (0, "900"), (0, "925"), (0, "000"),
            (2, "03/12/2026"),
            (3, 10000), (3, -1),
            (4, 100000000),
            (5, "X"),
            (6, "Z"), (6, ""),
            (7, -1.0),  # negativo en factura
        ]
        for idx, value in bad_cases:
            args = list(ok)
            args[idx] = value
            with self.assertRaises(ValueError, msg="campo %d = %r" % (idx, value)):
                sifere.build_percepcion_record(*args)

    def test_join_records(self):
        self.assertEqual(sifere.join_records([]), b"")
        self.assertEqual(sifere.join_records(["a", "b"]), b"a\r\nb\r\n")

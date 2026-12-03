# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
import base64
from datetime import date

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.l10n_ar.tests.common import TestArCommon


@tagged("post_install", "-at_install", "trx_l10n_ar_sifere")
class TestSifereWizard(TestArCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["account.tax.group"].search([("company_id", "=", cls.company_ri.id)])._l10n_ar_sifere_autodetect()
        cls.perc_ba = cls._sifere_perception_tax("percepcion_iibb_ba", 3.0)
        cls.perc_caba = cls._sifere_perception_tax("percepcion_iibb_caba", 2.0)
        cls.perc_chaco = cls._sifere_perception_tax("percepcion_iibb_ha", 1.0)
        cls.iva_21_purchase = cls.tax_21_purchase
        cls.doc_fa_a = cls._sifere_doc_type("1")
        cls.doc_nd_a = cls._sifere_doc_type("2")
        cls.doc_nc_a = cls._sifere_doc_type("3")
        cls.doc_re_a = cls._sifere_doc_type("4")
        cls.doc_despacho = cls._sifere_doc_type("66")
        # CUIT del agente que percibe en los comprobantes de prueba.
        cls.vendor = cls.res_partner_adhoc  # 30714295698

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @classmethod
    def _sifere_perception_tax(cls, group_suffix, percent):
        group = cls.env.ref("account.%s_tax_group_%s" % (cls.company_ri.id, group_suffix))
        return cls.env["account.tax"].create({
            "name": "Test %s %s%%" % (group.name, percent),
            "type_tax_use": "purchase",
            "amount_type": "percent",
            "amount": percent,
            "tax_group_id": group.id,
            "company_id": cls.company_ri.id,
            "country_id": cls.env.ref("base.ar").id,
        })

    @classmethod
    def _sifere_doc_type(cls, code):
        return cls.env["l10n_latam.document.type"].search(
            [("code", "=", code), ("country_id.code", "=", "AR")], limit=1
        )

    def _bill(self, number, taxes, move_type="in_invoice", doc_type=None, invoice_date=date(2026, 11, 10),
              accounting_date=None, price=1000.0, partner=None, post=True):
        bill = self.env["account.move"].with_company(self.company_ri).create({
            "move_type": move_type,
            "partner_id": (partner or self.vendor).id,
            "invoice_date": invoice_date,
            "date": accounting_date or invoice_date,
            "l10n_latam_document_type_id": (doc_type or self.doc_fa_a).id,
            "l10n_latam_document_number": number,
            "invoice_line_ids": [Command.create({
                "name": "Mercadería",
                "price_unit": price,
                "quantity": 1,
                "tax_ids": [Command.set((self.iva_21_purchase | taxes).ids)],
            })],
        })
        if post:
            bill.action_post()
        return bill

    def _run(self, date_from=date(2026, 11, 1), date_to=date(2026, 11, 30)):
        wizard = self.env["l10n_ar.sifere.percepciones.wizard"].with_company(self.company_ri).create({
            "company_id": self.company_ri.id,
            "date_from": date_from,
            "date_to": date_to,
        })
        wizard.action_generate()
        return wizard

    @staticmethod
    def _records(wizard):
        return base64.b64decode(wizard.file_content).decode("ISO-8859-1").split("\r\n")[:-1]

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------
    def test_autodetect_jurisdiction(self):
        group_ha = self.env.ref("account.%s_tax_group_percepcion_iibb_ha" % self.company_ri.id)
        group_caba = self.env.ref("account.%s_tax_group_percepcion_iibb_caba" % self.company_ri.id)
        self.assertEqual(group_ha.l10n_ar_sifere_state_id, self.env.ref("base.state_ar_h"))
        self.assertEqual(group_ha.l10n_ar_sifere_code, "906")
        self.assertEqual(group_caba.l10n_ar_sifere_code, "901")
        groups = self.env["account.tax.group"].search([
            ("company_id", "=", self.company_ri.id), ("l10n_ar_tribute_afip_code", "=", "07"),
        ])
        self.assertEqual(len(groups), 24)
        self.assertEqual(
            sorted(groups.mapped("l10n_ar_sifere_code")), ["%d" % c for c in range(901, 925)]
        )
        # No pisa un valor cargado a mano.
        group_ha.l10n_ar_sifere_state_id = self.env.ref("base.state_ar_l")
        group_ha._l10n_ar_sifere_autodetect()
        self.assertEqual(group_ha.l10n_ar_sifere_code, "911")

    def test_records(self):
        fa = self._bill("00005-00001234", self.perc_ba | self.perc_caba)
        nd = self._bill("00005-00000077", self.perc_chaco, doc_type=self.doc_nd_a, invoice_date=date(2026, 11, 12))
        nc = self._bill("00005-00000088", self.perc_ba, move_type="in_refund", doc_type=self.doc_nc_a,
                        invoice_date=date(2026, 11, 15), price=500.0)
        re_ = self._bill("00003-00000009", self.perc_caba, doc_type=self.doc_re_a, invoice_date=date(2026, 11, 20))
        # Fuera del período, en borrador o sin percepción: no salen.
        self._bill("00005-00001300", self.perc_ba, invoice_date=date(2026, 12, 1))
        self._bill("00005-00001301", self.perc_ba, post=False)
        self._bill("00005-00001302", self.env["account.tax"])
        # Fecha de factura de octubre registrada en noviembre: sale con la fecha de la factura.
        late = self._bill("00005-00001100", self.perc_chaco, invoice_date=date(2026, 10, 28),
                          accounting_date=date(2026, 11, 2))

        wizard = self._run()
        records = self._records(wizard)
        self.assertEqual(wizard.record_count, 6)
        self.assertEqual(len(records), 6)
        self.assertTrue(all(len(r) == 51 for r in records))
        expected = {
            "90230-71429569-810/11/2026000500001234FA00000030,00",  # 3% de 1000, PBA
            "90130-71429569-810/11/2026000500001234FA00000020,00",  # 2% de 1000, CABA
            "90630-71429569-812/11/2026000500000077DA00000010,00",  # ND, Chaco
            "90230-71429569-815/11/2026000500000088CA-0000015,00",  # NC, PBA, negativa
            "90130-71429569-820/11/2026000300000009RA00000020,00",  # recibo, CABA
            "90630-71429569-828/10/2026000500001100FA00000010,00",  # fecha de la factura
        }
        self.assertEqual(set(records), expected)
        self.assertAlmostEqual(wizard.amount_total, 30 + 20 + 10 - 15 + 20 + 10)
        self.assertEqual(set(wizard.line_ids.move_id.ids), {fa.id, nd.id, nc.id, re_.id, late.id})
        self.assertIn("902", wizard.summary)
        self.assertTrue(wizard.file_name.startswith("SIFERE_percepciones_202611_"))
        self.assertFalse(wizard.warnings)

    def test_same_jurisdiction_grouped(self):
        """Dos impuestos de la misma provincia en un comprobante: un solo registro
        (SIFERE rechaza CUIT + tipo + sucursal + número repetidos)."""
        perc_ba_2 = self._sifere_perception_tax("percepcion_iibb_ba", 1.5)
        self._bill("00005-00002000", self.perc_ba | perc_ba_2)
        records = self._records(self._run())
        self.assertEqual(records, ["90230-71429569-810/11/2026000500002000FA00000045,00"])

    def test_customs_excluded_with_warning(self):
        self._bill("00005-00003000", self.perc_ba)
        dispatch = self.env["account.move"].with_company(self.company_ri).create({
            "move_type": "in_invoice",
            "partner_id": self.vendor.id,
            "invoice_date": date(2026, 11, 10),
            "l10n_latam_document_type_id": self.doc_despacho.id,
            "l10n_latam_document_number": "26001IC04000123A",
            "invoice_line_ids": [Command.create({
                "name": "Despacho", "price_unit": 1000, "quantity": 1,
                "tax_ids": [Command.set((self.iva_21_purchase | self.perc_caba).ids)],
            })],
        })
        dispatch.action_post()
        wizard = self._run()
        self.assertEqual(wizard.record_count, 1)
        self.assertIn(dispatch.name, wizard.warnings)

    def test_errors(self):
        # Grupo propio sin jurisdicción.
        group = self.env["account.tax.group"].create({
            "name": "Perc IIBB propia",
            "company_id": self.company_ri.id,
            "country_id": self.env.ref("base.ar").id,
            "l10n_ar_tribute_afip_code": "07",
        })
        tax = self.env["account.tax"].create({
            "name": "Perc propia 1%", "type_tax_use": "purchase", "amount_type": "percent", "amount": 1.0,
            "tax_group_id": group.id, "company_id": self.company_ri.id,
            "country_id": self.env.ref("base.ar").id,
        })
        self._bill("00005-00004000", tax)
        with self.assertRaisesRegex(UserError, "Perc IIBB propia"):
            self._run()
        group.l10n_ar_sifere_state_id = self.env.ref("base.state_ar_r")
        self.assertEqual(self._records(self._run())[0][:3], "916")

    def test_cuit_with_other_identification_type(self):
        vendor = self.env["res.partner"].create({
            "name": "Proveedor con CUIT como VAT",
            "vat": "30123456781",
            "l10n_latam_identification_type_id": self.env.ref("l10n_latam_base.it_vat").id,
            "l10n_ar_afip_responsibility_type_id": self.env.ref("l10n_ar.res_IVARI").id,
            "country_id": self.env.ref("base.ar").id,
        })
        self._bill("00008-00000016", self.perc_ba, partner=vendor)
        wizard = self._run()
        self.assertEqual(self._records(wizard)[0][3:16], "30-12345678-1")
        self.assertIn("conviene cambiarlo a CUIT", wizard.warnings)

    def test_vendor_without_cuit(self):
        vendor = self.env["res.partner"].create({
            "name": "Proveedor sin CUIT",
            "l10n_ar_afip_responsibility_type_id": self.env.ref("l10n_ar.res_IVARI").id,
        })
        self._bill("00008-00000017", self.perc_ba, partner=vendor)
        with self.assertRaisesRegex(UserError, "Proveedor sin CUIT"):
            self._run()

    def test_no_data(self):
        with self.assertRaises(UserError):
            self._run()

    def test_other_company_ignored(self):
        self._bill("00005-00005000", self.perc_ba)
        wizard = self.env["l10n_ar.sifere.percepciones.wizard"].create({
            "company_id": self.company_mono.id,
            "date_from": date(2026, 11, 1),
            "date_to": date(2026, 11, 30),
        })
        with self.assertRaises(UserError):
            wizard.action_generate()

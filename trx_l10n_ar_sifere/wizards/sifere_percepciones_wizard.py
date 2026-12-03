# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
"""Wizard: TXT de percepciones de IIBB sufridas para importar en SIFERE WEB.

SIFERE WEB → Declaración jurada mensual → Carga de deducciones →
Percepciones → importación por lotes.

Toma las percepciones de IIBB (tributo ARCA 07) de los comprobantes de
proveedor publicados con fecha contable dentro del período y arma un
registro por comprobante y jurisdicción. Incluye las percepciones SIRCIP:
el agente las atribuye a una provincia y se cargan con el impuesto de esa
provincia.

Quedan afuera, con aviso:
- Despachos de importación (66/67): las percepciones aduaneras se cargan
  en el ítem "Percepciones Aduaneras" (SIRPEI), no en este archivo.
"""
import base64
import logging
from collections import OrderedDict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import Command, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero

from ..lib import sifere

_logger = logging.getLogger(__name__)

IIBB_TRIBUTE_CODE = "07"
MAX_ERRORS_SHOWN = 30


def _default_date_from():
    return date.today().replace(day=1) - relativedelta(months=1)


def _default_date_to():
    return date.today().replace(day=1) - relativedelta(days=1)


class SiferePercepcionesWizard(models.TransientModel):
    _name = "l10n_ar.sifere.percepciones.wizard"
    _description = "SIFERE WEB — TXT de percepciones de IIBB sufridas"

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_from = fields.Date(
        string="Desde",
        required=True,
        default=lambda self: _default_date_from(),
        help="Fecha contable desde. Por defecto, el primer día del mes anterior.",
    )
    date_to = fields.Date(
        string="Hasta",
        required=True,
        default=lambda self: _default_date_to(),
        help="Fecha contable hasta. Por defecto, el último día del mes anterior.",
    )
    state = fields.Selection(
        [("draft", "Configurar"), ("done", "Listo")],
        default="draft",
    )
    line_ids = fields.One2many(
        "l10n_ar.sifere.percepciones.wizard.line",
        "wizard_id",
        string="Percepciones",
        readonly=True,
    )
    record_count = fields.Integer(string="Registros", readonly=True)
    amount_total = fields.Monetary(string="Total", currency_field="currency_id", readonly=True)
    summary = fields.Text(string="Total por jurisdicción", readonly=True)
    warnings = fields.Text(string="Avisos", readonly=True)
    file_name = fields.Char(readonly=True)
    file_content = fields.Binary(string="Archivo", readonly=True, attachment=False)

    # ------------------------------------------------------------------
    # Botón
    # ------------------------------------------------------------------
    def action_generate(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError(self.env._("La fecha 'Desde' tiene que ser anterior o igual a 'Hasta'."))

        rows, warnings = self._l10n_ar_sifere_compute_rows()
        if not rows:
            raise UserError(self.env._(
                "No hay percepciones de IIBB sufridas en comprobantes de proveedor publicados de "
                "%(company)s con fecha contable entre %(date_from)s y %(date_to)s.",
                company=self.company_id.name,
                date_from=self.date_from,
                date_to=self.date_to,
            ))

        totals = OrderedDict()
        for row in rows:
            key = "%s %s" % (row["jurisdiction_code"], row["jurisdiction_name"])
            totals[key] = totals.get(key, 0.0) + row["amount"]
        summary = "\n".join(
            "%s: %s" % (key, self._l10n_ar_sifere_fmt(amount)) for key, amount in sorted(totals.items())
        )

        company_cuit = (self.company_id.partner_id.l10n_ar_vat or self.company_id.vat or "").replace("-", "")
        self.line_ids.unlink()
        self.write({
            "state": "done",
            "line_ids": [
                Command.create({k: v for k, v in row.items() if k != "jurisdiction_name"})
                for row in rows
            ],
            "record_count": len(rows),
            "amount_total": sum(row["amount"] for row in rows),
            "summary": summary,
            "warnings": "\n".join(warnings) or False,
            "file_name": "SIFERE_percepciones_%s_%s.txt" % (self.date_from.strftime("%Y%m"), company_cuit or self.company_id.id),
            "file_content": base64.b64encode(sifere.join_records([row["record"] for row in rows])),
        })
        _logger.info(
            "SIFERE percepciones %s [%s..%s]: %d registros, total %.2f",
            self.company_id.name, self.date_from, self.date_to, len(rows), self.amount_total,
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "context": self.env.context,
        }

    def action_back(self):
        self.ensure_one()
        self.line_ids.unlink()
        self.write({
            "state": "draft",
            "file_name": False,
            "file_content": False,
            "summary": False,
            "warnings": False,
            "record_count": 0,
            "amount_total": 0.0,
        })
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "context": self.env.context,
        }

    # ------------------------------------------------------------------
    # Cálculo
    # ------------------------------------------------------------------
    def _l10n_ar_sifere_get_tax_lines(self):
        """Líneas de impuesto de percepción IIBB en comprobantes de proveedor."""
        self.ensure_one()
        return self.env["account.move.line"].search([
            ("company_id", "=", self.company_id.id),
            ("parent_state", "=", "posted"),
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            ("move_id.move_type", "in", ("in_invoice", "in_refund")),
            ("tax_line_id", "!=", False),
            ("tax_line_id.type_tax_use", "=", "purchase"),
            ("tax_line_id.tax_group_id.l10n_ar_tribute_afip_code", "=", IIBB_TRIBUTE_CODE),
        ], order="date, move_id, id")

    def _l10n_ar_sifere_compute_rows(self):
        """Devuelve (rows, warnings). Levanta UserError con todos los errores
        bloqueantes juntos (falta CUIT, falta jurisdicción, número inválido)."""
        self.ensure_one()
        precision = self.company_id.currency_id.decimal_places
        errors = []
        warnings = []
        customs = self.env["account.move"]

        # (move, código jurisdicción) -> importe
        grouped = OrderedDict()
        group_without_code = self.env["account.tax.group"]
        for line in self._l10n_ar_sifere_get_tax_lines():
            move = line.move_id
            if move.l10n_latam_document_type_id.code in sifere.CUSTOMS_DOC_CODES:
                customs |= move
                continue
            tax = line.tax_line_id
            code = tax.tax_group_id._l10n_ar_sifere_get_code(tax)
            if not code:
                group_without_code |= tax.tax_group_id
                continue
            key = (move.id, code)
            grouped[key] = grouped.get(key, 0.0) + line.balance

        for group in group_without_code:
            errors.append(self.env._(
                "El grupo de impuestos '%(group)s' no tiene jurisdicción SIFERE: cargala en "
                "Contabilidad → Configuración → Grupos de impuestos.",
                group=group.name,
            ))

        states = self.env["res.country.state"].search([("country_id.code", "=", "AR")])
        name_by_code = {sifere.STATE_CODE_TO_SIFERE.get(s.code): s.name for s in states}

        rows = []
        Move = self.env["account.move"]
        for (move_id, code), amount in grouped.items():
            amount = self.company_id.currency_id.round(amount)
            if float_is_zero(amount, precision_digits=precision):
                continue
            move = Move.browse(move_id)
            row, row_errors, row_warnings = self._l10n_ar_sifere_prepare_row(move, code, amount)
            errors += row_errors
            warnings += row_warnings
            if row:
                row["jurisdiction_name"] = name_by_code.get(code, "")
                rows.append(row)

        if customs:
            warnings.append(self.env._(
                "No se incluyeron %(count)s despachos de importación: las percepciones aduaneras "
                "se cargan en el ítem Percepciones Aduaneras de SIFERE WEB. %(docs)s",
                count=len(customs),
                docs=", ".join(customs.mapped("name")),
            ))

        if errors:
            shown = errors[:MAX_ERRORS_SHOWN]
            if len(errors) > MAX_ERRORS_SHOWN:
                shown.append(self.env._("... y %(count)s errores más.", count=len(errors) - MAX_ERRORS_SHOWN))
            raise UserError(
                self.env._("No se puede generar el archivo SIFERE:") + "\n\n- " + "\n- ".join(shown)
            )
        return rows, warnings

    def _l10n_ar_sifere_prepare_row(self, move, code, amount):
        """Arma la fila (dict para la línea del wizard + registro TXT) de un
        comprobante y una jurisdicción. Devuelve (row | None, errors, warnings)."""
        errors = []
        warnings = []
        partner = move.commercial_partner_id
        cuit = partner.l10n_ar_vat
        if not cuit and sifere.is_valid_cuit(partner.vat):
            # CUIT válida cargada con otro tipo de identificación: se informa igual.
            cuit = partner.vat
            warnings.append(self.env._(
                "%(move)s: el proveedor %(partner)s tiene la CUIT %(vat)s cargada con tipo de "
                "identificación '%(idtype)s'; conviene cambiarlo a CUIT.",
                move=move.name, partner=partner.name, vat=partner.vat,
                idtype=partner.l10n_latam_identification_type_id.name or "",
            ))
        if not cuit:
            errors.append(self.env._(
                "%(move)s: el proveedor %(partner)s no tiene CUIT.", move=move.name, partner=partner.name,
            ))

        doc_type = move.l10n_latam_document_type_id
        pos, number = 0, 0
        try:
            pos, number = sifere.split_document_number(move.l10n_latam_document_number)
        except ValueError:
            errors.append(self.env._(
                "%(move)s: no se pudo leer el número de comprobante '%(number)s'.",
                move=move.name, number=move.l10n_latam_document_number or "",
            ))
        if pos > sifere.MAX_POS:
            warnings.append(self.env._(
                "%(move)s: el punto de venta %(pos)s tiene más de 4 dígitos; se informan los últimos 4.",
                move=move.name, pos=pos,
            ))
            pos = pos % (sifere.MAX_POS + 1)
        if number > sifere.MAX_NUMBER:
            errors.append(self.env._(
                "%(move)s: el número %(number)s tiene más de 8 dígitos.", move=move.name, number=number,
            ))

        vtype = sifere.voucher_type(doc_type.code or None, doc_type.internal_type or None, move.move_type == "in_refund")
        letter = sifere.voucher_letter(doc_type.l10n_ar_letter, vtype)
        if amount < 0 and vtype != "C":
            errors.append(self.env._(
                "%(move)s: la percepción da negativa (%(amount)s) y el comprobante no es nota de "
                "crédito; SIFERE sólo acepta importes negativos en notas de crédito.",
                move=move.name, amount=self._l10n_ar_sifere_fmt(amount),
            ))
        if errors:
            return None, errors, warnings

        perception_date = move.invoice_date or move.date
        record = sifere.build_percepcion_record(code, cuit, perception_date, pos, number, vtype, letter, amount)
        row = {
            "move_id": move.id,
            "partner_id": partner.id,
            "jurisdiction_code": code,
            "cuit": sifere.format_cuit(cuit),
            "perception_date": perception_date,
            "voucher_type": vtype,
            "voucher_letter": letter.strip(),
            "pos": pos,
            "number": number,
            "amount": amount,
            "record": record,
        }
        return row, errors, warnings

    def _l10n_ar_sifere_fmt(self, amount):
        return "%s %s" % (
            self.company_id.currency_id.symbol or "",
            "{:,.2f}".format(amount).replace(",", "X").replace(".", ",").replace("X", "."),
        )


class SiferePercepcionesWizardLine(models.TransientModel):
    _name = "l10n_ar.sifere.percepciones.wizard.line"
    _description = "SIFERE WEB — percepción a informar"
    _order = "jurisdiction_code, perception_date, id"

    wizard_id = fields.Many2one("l10n_ar.sifere.percepciones.wizard", required=True, ondelete="cascade")
    currency_id = fields.Many2one(related="wizard_id.currency_id")
    move_id = fields.Many2one("account.move", string="Comprobante", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Agente de percepción", readonly=True)
    jurisdiction_code = fields.Char(string="Jurisdicción", readonly=True)
    cuit = fields.Char(string="CUIT", readonly=True)
    perception_date = fields.Date(string="Fecha", readonly=True)
    voucher_type = fields.Char(string="Tipo", readonly=True)
    voucher_letter = fields.Char(string="Letra", readonly=True)
    pos = fields.Integer(string="Sucursal", readonly=True)
    number = fields.Integer(string="Número", readonly=True)
    amount = fields.Monetary(string="Importe", currency_field="currency_id", readonly=True)
    record = fields.Char(string="Registro", readonly=True)

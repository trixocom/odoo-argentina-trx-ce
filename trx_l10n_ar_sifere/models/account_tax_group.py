# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
import logging

from odoo import api, fields, models

from ..lib import sifere

_logger = logging.getLogger(__name__)


class AccountTaxGroup(models.Model):
    _inherit = "account.tax.group"

    l10n_ar_sifere_state_id = fields.Many2one(
        "res.country.state",
        string="Jurisdicción SIFERE",
        domain="[('country_id.code', '=', 'AR')]",
        ondelete="restrict",
        help="Provincia a la que corresponden las percepciones de IIBB de este grupo. "
        "Define el código de jurisdicción (901..924) del archivo de percepciones "
        "para SIFERE WEB. En los grupos del plan de cuentas argentino se completa solo.",
    )
    l10n_ar_sifere_code = fields.Char(
        string="Código SIFERE",
        compute="_compute_l10n_ar_sifere_code",
    )

    @api.depends("l10n_ar_sifere_state_id")
    def _compute_l10n_ar_sifere_code(self):
        for group in self:
            group.l10n_ar_sifere_code = sifere.STATE_CODE_TO_SIFERE.get(
                group.l10n_ar_sifere_state_id.code or ""
            ) or False

    def _l10n_ar_sifere_autodetect(self):
        """Completa la jurisdicción de los grupos de percepción IIBB del plan
        l10n_ar que todavía no la tienen, a partir de su xmlid. No pisa
        valores cargados a mano."""
        groups = self.filtered(lambda g: not g.l10n_ar_sifere_state_id)
        if not groups:
            return
        states = self.env["res.country.state"].search([("country_id.code", "=", "AR")])
        state_by_code = {s.code: s for s in states}
        xmlids = groups.get_external_id()
        updated = 0
        for group in groups:
            state_code = sifere.state_code_from_tax_group_xmlid(xmlids.get(group.id))
            state = state_by_code.get(state_code)
            if state:
                group.l10n_ar_sifere_state_id = state
                updated += 1
        if updated:
            _logger.info("SIFERE: jurisdicción asignada a %d grupos de impuestos", updated)

    def _l10n_ar_sifere_get_code(self, tax=None):
        """Código de jurisdicción SIFERE del grupo (o de `tax`), o False.

        Orden: jurisdicción cargada en el grupo; jurisdicción del impuesto
        (`l10n_ar_state_id`, si l10n_ar_withholding está instalado); xmlid del
        grupo del plan l10n_ar.
        """
        self.ensure_one()
        if self.l10n_ar_sifere_state_id:
            return self.l10n_ar_sifere_code
        if tax is not None and "l10n_ar_state_id" in tax._fields and tax.l10n_ar_state_id:
            code = sifere.STATE_CODE_TO_SIFERE.get(tax.l10n_ar_state_id.code or "")
            if code:
                return code
        state_code = sifere.state_code_from_tax_group_xmlid(self.get_external_id().get(self.id))
        return sifere.STATE_CODE_TO_SIFERE.get(state_code or "") or False

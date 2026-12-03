# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    def _load(self, template_code, company, install_demo, force_create=True):
        res = super()._load(template_code, company, install_demo, force_create=force_create)
        # Compañías creadas (o planes recargados) después de instalar el módulo.
        if company.account_fiscal_country_id.code == "AR":
            self.env["account.tax.group"].search(
                [("company_id", "=", company.id), ("l10n_ar_sifere_state_id", "=", False)]
            )._l10n_ar_sifere_autodetect()
        return res

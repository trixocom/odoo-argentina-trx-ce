# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
from . import models
from . import wizards


def post_init_hook(env):
    """Asigna la jurisdicción SIFERE a los grupos de percepción IIBB del plan
    l10n_ar de las compañías existentes."""
    env["account.tax.group"].with_context(active_test=False).search(
        [("l10n_ar_sifere_state_id", "=", False)]
    )._l10n_ar_sifere_autodetect()

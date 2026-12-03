# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
{
    "name": "Argentina IIBB — SIFERE WEB: percepciones sufridas",
    "version": "19.0.1.0.0",
    "category": "Accounting/Localizations/Reporting",
    "summary": "TXT de percepciones de IIBB sufridas (incluye SIRCIP) para importar en SIFERE WEB",
    "description": """
Genera el archivo de importación de percepciones de Ingresos Brutos sufridas
para SIFERE WEB (Convenio Multilateral): Declaración jurada mensual →
Carga de deducciones → Percepciones → importación por lotes.

* Toma las percepciones de IIBB (tributo ARCA 07) de los comprobantes de
  proveedor publicados con fecha contable en el período: facturas, notas de
  débito, recibos y notas de crédito (con importe negativo).
* Un registro por comprobante y jurisdicción, en el formato fijo de 51
  posiciones de SIFERE (jurisdicción 901..924, CUIT del agente, fecha,
  sucursal, número, tipo, letra, importe).
* La jurisdicción sale del grupo de impuestos. En los grupos de percepción
  IIBB del plan de cuentas argentino se completa sola; en grupos propios se
  carga a mano (Contabilidad → Configuración → Grupos de impuestos).
* Las percepciones SIRCIP se cargan con el impuesto de la provincia a la que
  las atribuye el agente, así que salen en el mismo archivo.
* Los despachos de importación quedan afuera con aviso: las percepciones
  aduaneras van en el ítem Percepciones Aduaneras (SIRPEI).

Menú: Contabilidad → Informes → SIFERE (Convenio Multilateral) →
Percepciones sufridas (TXT).

Sólo depende de `l10n_ar` (Community).
    """,
    "author": "Trixocom",
    "website": "https://trixocom.com",
    "license": "LGPL-3",
    "depends": [
        "l10n_ar",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/account_tax_group_views.xml",
        "wizards/sifere_percepciones_wizard_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}

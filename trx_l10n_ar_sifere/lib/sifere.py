# Part of l10n-ar-edi-community. See LICENSE file for full copyright and licensing details.
"""Formato de importación de percepciones de IIBB sufridas en SIFERE WEB.

Lib pura (sin Odoo) para poder testearla aislada.

Diseño de registro (longitud fija, 51 caracteres, sin separadores, la coma
es el separador decimal). Publicado por las jurisdicciones como "formato
SIFERE", p. ej. Rentas Córdoba (RN 1/2023, Anexo VII-B) y ART Río Negro
(PERCEPCIONES_IB_FORMATO_ARCHIVO.pdf):

    Campo                          Tipo    Long  Desde Hasta
    Código de jurisdicción         Num.       3      1     3   901..924
    CUIT del agente de percepción  Texto     13      4    16   99-99999999-9
    Fecha de la percepción         Fecha     10     17    26   dd/mm/aaaa
    Número de sucursal             Num.       4     27    30
    Número de constancia           Num.       8     31    38
    Tipo de comprobante            Texto      1     39    39   F R D C O
    Letra del comprobante          Texto      1     40    40   A B C E M o blanco
    Importe percibido              Num.      11     41    51   99999999,99

- Tipo: F factura, R recibo, D nota de débito, C nota de crédito, O otros.
- Importe negativo sólo con tipo C: "-0000123,45" (el signo ocupa la
  primera posición).
- La fecha (año-mes) no puede ser posterior al período que se declara.
"""
import re
from datetime import date

RECORD_LENGTH = 51

# Códigos de jurisdicción del Convenio Multilateral (901..924), por código
# ISO 3166-2:AR de la provincia (es el `code` de res.country.state en Odoo).
STATE_CODE_TO_SIFERE = {
    "C": "901",  # Ciudad Autónoma de Buenos Aires
    "B": "902",  # Buenos Aires
    "K": "903",  # Catamarca
    "X": "904",  # Córdoba
    "W": "905",  # Corrientes
    "H": "906",  # Chaco
    "U": "907",  # Chubut
    "E": "908",  # Entre Ríos
    "P": "909",  # Formosa
    "Y": "910",  # Jujuy
    "L": "911",  # La Pampa
    "F": "912",  # La Rioja
    "M": "913",  # Mendoza
    "N": "914",  # Misiones
    "Q": "915",  # Neuquén
    "R": "916",  # Río Negro
    "A": "917",  # Salta
    "J": "918",  # San Juan
    "D": "919",  # San Luis
    "Z": "920",  # Santa Cruz
    "S": "921",  # Santa Fe
    "G": "922",  # Santiago del Estero
    "V": "923",  # Tierra del Fuego
    "T": "924",  # Tucumán
}

# Grupos de impuestos de percepción IIBB que trae el plan de cuentas de
# l10n_ar (xmlid `<company_id>_tax_group_percepcion_iibb_<sufijo>`):
# sufijo -> código ISO de la provincia.
TAX_GROUP_XMLID_MARK = "tax_group_percepcion_iibb_"
TAX_GROUP_SUFFIX_TO_STATE_CODE = {
    "caba": "C",
    "ba": "B",
    "ca": "K",
    "co": "X",
    "rr": "W",
    "ha": "H",
    "ct": "U",
    "er": "E",
    "fo": "P",
    "ju": "Y",
    "lp": "L",
    "lr": "F",
    "za": "M",
    "mi": "N",
    "ne": "Q",
    "rn": "R",
    "sa": "A",
    "nn": "J",
    "sl": "D",
    "az": "Z",
    "sf": "S",
    "se": "G",
    "tf": "V",
    "tn": "T",
}

# Códigos ARCA de recibos (A, B, C, M): van como tipo "R".
RECEIPT_DOC_CODES = frozenset({"4", "9", "15", "54"})
# Despacho de importación / importación de servicios: las percepciones
# aduaneras van por otro ítem de SIFERE WEB (SIRPEI), no en este archivo.
CUSTOMS_DOC_CODES = frozenset({"66", "67"})

VALID_LETTERS = frozenset("ABCEM")
VALID_VOUCHER_TYPES = frozenset("FRDCO")

MAX_POS = 9999
MAX_NUMBER = 99999999


def state_code_from_tax_group_xmlid(xmlid):
    """Código ISO de la provincia a partir del xmlid de un grupo de
    percepción IIBB del plan l10n_ar, o None si no es uno de esos."""
    if not xmlid or TAX_GROUP_XMLID_MARK not in xmlid:
        return None
    suffix = xmlid.rsplit(TAX_GROUP_XMLID_MARK, 1)[1]
    return TAX_GROUP_SUFFIX_TO_STATE_CODE.get(suffix)


def is_valid_cuit(cuit):
    """Valida el dígito verificador de una CUIT/CUIL (11 dígitos)."""
    digits = re.sub(r"\D", "", cuit or "")
    if len(digits) != 11:
        return False
    weights = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    total = sum(int(d) * w for d, w in zip(digits[:10], weights))
    check = 11 - total % 11
    check = {11: 0, 10: 9}.get(check, check)
    return check == int(digits[10])


def format_cuit(cuit):
    """'30714295698' -> '30-71429569-8'. Acepta guiones o espacios."""
    digits = re.sub(r"\D", "", cuit or "")
    if len(digits) != 11:
        raise ValueError("CUIT inválido: %r" % (cuit,))
    return "%s-%s-%s" % (digits[:2], digits[2:10], digits[10])


def format_amount(amount):
    """Importe con 2 decimales, coma decimal, ceros a izquierda, 11 posiciones.

    1234.5 -> '00001234,50'; -1234.5 -> '-0001234,50'.
    """
    cents = int(round(abs(amount) * 100))
    if amount < 0 and cents:
        body = "%09d" % cents  # 7 enteros + 2 decimales
        res = "-%s,%s" % (body[:-2], body[-2:])
    else:
        body = "%010d" % cents  # 8 enteros + 2 decimales
        res = "%s,%s" % (body[:-2], body[-2:])
    if len(res) != 11:
        raise ValueError("Importe fuera de rango para SIFERE: %s" % amount)
    return res


def split_document_number(document_number):
    """'00005-00001234' -> (5, 1234). Devuelve (pos, número) como int."""
    parts = (document_number or "").split("-")
    if len(parts) != 2:
        raise ValueError("Número de comprobante sin formato PPPPP-NNNNNNNN: %r" % (document_number,))
    pos = re.sub(r"\D", "", parts[0])
    number = re.sub(r"\D", "", parts[1])
    if not pos or not number:
        raise ValueError("Número de comprobante sin formato PPPPP-NNNNNNNN: %r" % (document_number,))
    return int(pos), int(number)


def voucher_type(doc_code, internal_type, is_refund):
    """Tipo de comprobante SIFERE (F, R, D, C, O).

    :param doc_code: código ARCA del tipo de documento (str) o None.
    :param internal_type: `internal_type` de l10n_latam.document.type
        ('invoice', 'debit_note', 'credit_note') o None.
    :param is_refund: True si el asiento es una nota de crédito de proveedor
        (move_type in_refund). Se usa sólo si no hay tipo de documento.
    """
    if doc_code in RECEIPT_DOC_CODES:
        return "R"
    if internal_type == "credit_note":
        return "C"
    if internal_type == "debit_note":
        return "D"
    if internal_type == "invoice":
        return "F"
    if is_refund:
        return "C"
    return "O"


def voucher_letter(letter, vtype):
    """Letra del comprobante; blanco si no es A, B, C, E o M, o si el tipo es O."""
    if vtype == "O":
        return " "
    letter = (letter or "").strip().upper()
    return letter if letter in VALID_LETTERS else " "


def build_percepcion_record(jurisdiction, cuit, perception_date, pos, number, vtype, letter, amount):
    """Arma un registro de 51 posiciones. Valida cada campo."""
    if not re.fullmatch(r"9(0[1-9]|1\d|2[0-4])", jurisdiction or ""):
        raise ValueError("Código de jurisdicción inválido: %r" % (jurisdiction,))
    if not isinstance(perception_date, date):
        raise ValueError("Fecha de percepción inválida: %r" % (perception_date,))
    if not 0 <= pos <= MAX_POS:
        raise ValueError("Número de sucursal fuera de rango (0..%d): %s" % (MAX_POS, pos))
    if not 0 <= number <= MAX_NUMBER:
        raise ValueError("Número de constancia fuera de rango (0..%d): %s" % (MAX_NUMBER, number))
    if vtype not in VALID_VOUCHER_TYPES:
        raise ValueError("Tipo de comprobante inválido: %r" % (vtype,))
    if len(letter) != 1 or (letter != " " and letter not in VALID_LETTERS):
        raise ValueError("Letra de comprobante inválida: %r" % (letter,))
    if amount < 0 and vtype != "C":
        raise ValueError("Importe negativo sólo admitido en notas de crédito (tipo C)")
    record = "%s%s%s%04d%08d%s%s%s" % (
        jurisdiction,
        format_cuit(cuit),
        perception_date.strftime("%d/%m/%Y"),
        pos,
        number,
        vtype,
        letter,
        format_amount(amount),
    )
    if len(record) != RECORD_LENGTH:
        raise ValueError("Registro de %d posiciones (se esperaban %d): %r" % (len(record), RECORD_LENGTH, record))
    return record


def join_records(records):
    """Une los registros con CRLF (con CRLF final) y codifica en ISO-8859-1."""
    if not records:
        return b""
    return ("\r\n".join(records) + "\r\n").encode("ISO-8859-1")

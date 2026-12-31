# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
from stdnum.exceptions import ValidationError as StdnumError
from stdnum.md import idno

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_md_vat_code = fields.Char(
        string="VAT Code (Moldova)",
        help="Code of the VAT registration. It is not the IDNO, which goes in the Tax ID field.",
    )

    def _l10n_md_get_idno(self):
        """IDNO of the commercial partner, or False when it is missing or not valid."""
        self.ensure_one()
        try:
            return idno.validate((self.commercial_partner_id.vat or "").upper().removeprefix("MD"))
        except StdnumError:
            return False

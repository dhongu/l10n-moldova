# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
from odoo import fields, models
from odoo.exceptions import UserError

from ..efactura_client import EfacturaError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_md_efactura_enabled = fields.Boolean(related="company_id.l10n_md_efactura_enabled", readonly=False)
    l10n_md_efactura_username = fields.Char(related="company_id.l10n_md_efactura_username", readonly=False)
    l10n_md_efactura_password = fields.Char(related="company_id.l10n_md_efactura_password", readonly=False)
    l10n_md_efactura_endpoint = fields.Char(related="company_id.l10n_md_efactura_endpoint", readonly=False)

    def action_l10n_md_efactura_test(self):
        """Read the company itself from the taxpayer register: a call that changes nothing."""
        self.ensure_one()
        idno = self.company_id.partner_id._l10n_md_get_idno()
        if not idno:
            raise UserError(self.env._("The Tax ID of the company is not a valid IDNO."))
        try:
            taxpayer = self.company_id._l10n_md_efactura_get_client().get_taxpayer(idno)
        except EfacturaError as error:
            raise UserError(str(error)) from error
        if not taxpayer:
            raise UserError(self.env._("The connection works, but e-Factura does not know the IDNO %s.", idno))
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": self.env._("The connection works. Company: %s", taxpayer["name"]),
            },
        }

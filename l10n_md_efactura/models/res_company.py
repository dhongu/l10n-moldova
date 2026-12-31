# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
from odoo import fields, models
from odoo.exceptions import UserError

from ..efactura_client import DEFAULT_ENDPOINT, EfacturaClient


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_md_efactura_enabled = fields.Boolean(string="Use e-Factura (Moldova)")
    l10n_md_efactura_username = fields.Char(string="e-Factura API User", groups="base.group_system")
    l10n_md_efactura_password = fields.Char(string="e-Factura API Password", groups="base.group_system")
    l10n_md_efactura_endpoint = fields.Char(
        string="e-Factura Service Address", default=DEFAULT_ENDPOINT, groups="base.group_system"
    )
    l10n_md_efactura_last_fetch = fields.Date(string="Last e-Factura Fetch", readonly=True)

    def _l10n_md_efactura_is_active(self):
        self.ensure_one()
        return self.l10n_md_efactura_enabled and self.account_fiscal_country_id.code == "MD"

    def _l10n_md_efactura_get_client(self):
        self.ensure_one()
        company = self.sudo()
        if not company.l10n_md_efactura_username or not company.l10n_md_efactura_password:
            raise UserError(self.env._("Fill in the e-Factura API user and password of %s in Settings.", self.name))
        return EfacturaClient(
            self.env,
            company.l10n_md_efactura_username,
            company.l10n_md_efactura_password,
            company.l10n_md_efactura_endpoint,
        )

# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
from odoo import api, models


class AccountMoveSend(models.AbstractModel):
    _inherit = "account.move.send"

    @api.model
    def _is_l10n_md_efactura_applicable(self, move):
        return (
            move.move_type == "out_invoice"
            and move.company_id._l10n_md_efactura_is_active()
            and move._l10n_md_efactura_can_send()
        )

    def _get_all_extra_edis(self) -> dict:
        # EXTENDS 'account'
        res = super()._get_all_extra_edis()
        res["l10n_md_efactura"] = {
            "label": self.env._("Send to e-Factura (Moldova)"),
            "is_applicable": self._is_l10n_md_efactura_applicable,
        }
        return res

    def _call_web_service_after_invoice_pdf_render(self, invoices_data):
        # EXTENDS 'account'
        res = super()._call_web_service_after_invoice_pdf_render(invoices_data)
        for invoice, invoice_data in invoices_data.items():
            if "l10n_md_efactura" not in invoice_data["extra_edis"]:
                continue
            errors = invoice._l10n_md_efactura_send(can_commit=self._can_commit())
            if errors:
                invoice_data["error"] = {
                    "error_title": self.env._("The invoice was not sent to e-Factura"),
                    "errors": errors,
                }
        return res

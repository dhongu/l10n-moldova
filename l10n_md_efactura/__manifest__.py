# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
{
    "name": "Moldova - e-Factura",
    "summary": "Send invoices to the Moldovan e-Factura system (SFS), follow their status and fetch vendor bills",
    "version": "19.0.1.0.0",
    "author": "Terrabit, Dorin Hongu",
    "website": "https://www.terrabit.ro",
    "category": "Accounting/Localizations/EDI",
    "countries": ["md"],
    "images": ["static/description/main_screenshot.png"],
    "license": "LGPL-3",
    # no consultant sheet yet: it is written after the first real test with an SFS API user
    "consultant_sheet": "none",
    "development_status": "Beta",
    "depends": ["account", "base_vat"],
    "data": [
        "data/ir_cron.xml",
        "views/account_move_views.xml",
        "views/res_config_settings_views.xml",
        "views/res_partner_views.xml",
    ],
    "installable": True,
    "maintainers": ["dhongu"],
}

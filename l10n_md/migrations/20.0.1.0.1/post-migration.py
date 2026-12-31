from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Set the default partner accounts on companies left without them.

    The template used to give them as `property_account_*` keys, ignored since Odoo 20.
    Values already set are kept.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', '=', 'md')]):
        chart = env['account.chart.template'].with_company(company)
        for fname, xmlid in (
            ('receivable_account_id', 'pcg_221'),
            ('payable_account_id', 'pcg_521'),
        ):
            if company[fname]:
                continue
            account = chart.ref(xmlid, raise_if_not_found=False)
            if account and account.active:
                company[fname] = account

import importlib.util

from odoo.addons.account.models.chart_template import TEMPLATE_DATA_KEYS
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests.common import tagged
from odoo.tools import file_path


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestMoldovaChart(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_chart_template('md')
    def setUpClass(cls):
        super().setUpClass()

    def _account(self, code):
        return self.env['account.account'].with_context(active_test=False).search([
            *self.env['account.account']._check_company_domain(self.env.company),
            ('code', '=', code),
        ], limit=1)

    def test_account_group_11_exists(self):
        account = self._account('112')
        self.assertTrue(account, 'Contul 112 (Imobilizări necorporale) nu a fost găsit')
        # În Odoo 20 grupele de conturi (account.group) sunt conturi părinte inactive
        group = account.parent_id
        self.assertEqual(group.code, '11')
        self.assertFalse(group.active)

    def test_vat_tax_exists(self):
        tax = self.env['account.tax'].search([
            *self.env['account.tax']._check_company_domain(self.env.company),
            ('name', '=', 'TVA 20%'),
            ('type_tax_use', '=', 'sale'),
        ], limit=1)
        self.assertTrue(tax, 'Taxa TVA 20% nu a fost găsită')
        self.assertEqual(tax.amount, 20.0)

    def test_partner_default_accounts(self):
        company = self.env.company
        self.assertEqual(company.receivable_account_id.code, '221')
        self.assertEqual(company.payable_account_id.code, '521')
        partner = self.env['res.partner'].create({'name': 'Partener MD'})
        self.assertEqual(partner.property_account_receivable_id.code, '221')
        self.assertEqual(partner.property_account_payable_id.code, '521')

    def test_template_keys_accepted(self):
        """Cheile necunoscute din șablon sunt ignorate în tăcere în lipsa contextului."""
        chart = self.env['account.chart.template'].with_context(l10n_check_fields_complete=True)
        data = chart._get_chart_template_data('md')
        template_data = data.pop('template_data')
        self.assertFalse(set(template_data) - TEMPLATE_DATA_KEYS)
        for model_name, records in data.items():
            fields = self.env[model_name]._fields
            unknown = {
                key
                for values in records.values()
                for key in values
                if key != '__translation_module__' and key.split('@')[0] not in fields
            }
            self.assertFalse(unknown, model_name)

    def test_migration_fills_only_empty_accounts(self):
        company = self.env.company
        path = file_path('l10n_md/migrations/20.0.1.0.1/post-migration.py')
        spec = importlib.util.spec_from_file_location('l10n_md_post_migration', path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)

        other_payable = self._account('521').copy({'code': '529'})
        company.receivable_account_id = False
        company.payable_account_id = other_payable
        partner = self.env['res.partner'].create({'name': 'Partener existent'})
        self.assertFalse(partner.property_account_receivable_id)

        script.migrate(self.env.cr, '20.0.1.0.0')
        self.env.invalidate_all()

        self.assertEqual(company.receivable_account_id.code, '221')
        self.assertEqual(company.payable_account_id, other_payable)
        self.assertEqual(partner.property_account_receivable_id.code, '221')

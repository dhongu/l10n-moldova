# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
"""Screenshots of the consultant sheet (RO) and of readme/USAGE.md (EN), and the demo GIF (EN).

The service of SFS is simulated by `FakeSfs`: nothing leaves the computer. The companies, the
fiscal codes and the bank account are fictitious.

Run it for this class only, otherwise the screenshots of the other modules are written again:
    python odoo/odoo-bin -c odoo.conf -d <db> --stop-after-init \
        -i l10n_md_efactura,l10n_md,accountant,deltatech_doc_screenshots \
        --test-tags=/l10n_md_efactura:TestEfacturaScreenshots
"""

import unittest

import requests

from odoo import Command
from odoo.tests import tagged

from .. import efactura_client
from .test_efactura import FakeSfs

try:
    from odoo.addons.deltatech_doc_screenshots.tests.screenshot_case import ScreenshotCase
except ImportError:
    ScreenshotCase = None

COMPANY_IDNO = "1000000000018"
BUYER_IDNO = "1000000000029"
SUPPLIER_IDNO = "1000000000030"

BILL_XML = f"""<Documents><Document><SupplierInfo>
    <IssuedDate>2026-12-14T00:00:00Z</IssuedDate>
    <Supplier IDNO="{SUPPLIER_IDNO}" Title="Papetărie Exemplu SRL" Address="str. Alba Iulia 20, Chișinău"
              CodTVA="0000030"/>
    <Buyer IDNO="{COMPANY_IDNO}" Title="Exemplu Distribuție SRL"/>
    <Merchandises>
        <Row Code="H80" Name="Hârtie A4, 80 g/mp" UnitOfMeasure="cutie" Quantity="10" UnitPriceWithoutTVA="250.00"
             TotalPriceWithoutTVA="2500.00" TVA="20" TotalTVA="500.00" TotalPrice="3000.00"/>
        <Row Code="B15" Name="Biblioraft 75 mm" UnitOfMeasure="buc" Quantity="20" UnitPriceWithoutTVA="45.00"
             TotalPriceWithoutTVA="900.00" TVA="20" TotalTVA="180.00" TotalPrice="1080.00"/>
    </Merchandises>
</SupplierInfo></Document></Documents>"""

WAIT = "await new Promise((resolve) => setTimeout(resolve, %d));"
SEND = "button[name='action_invoice_sent']"
TAB = "button.nav-link[name='l10n_md_efactura']"
MODAL_SEND = ".modal button[name='action_send_and_print']"
PAYABLES = "[data-menu-xmlid='account.menu_finance_payables']"
FETCH = "[data-menu-xmlid='l10n_md_efactura.menu_fetch_bills']"


class DemoSfs(FakeSfs):
    def GetTaxpayersInfo(self, request):
        return super().GetTaxpayersInfo(request).replace("Company SRL", "Exemplu Distribuție SRL")


def click(*selectors, pause=1500):
    """JavaScript that clicks the elements one after the other."""
    steps = "".join(f'document.querySelector("{selector}").click(); {WAIT % pause}' for selector in selectors)
    return f"async () => {{ {steps} }}"


@tagged("-at_install", "post_install", "fise_screenshots")
class TestEfacturaScreenshots(ScreenshotCase or object):
    screenshots_module = "l10n_md_efactura"

    @classmethod
    def setUpClass(cls):
        if ScreenshotCase is None:
            raise unittest.SkipTest("deltatech_doc_screenshots is not available")
        super().setUpClass()
        if "md" not in cls.env["account.chart.template"]._get_chart_template_mapping():
            raise unittest.SkipTest("the chart of accounts of l10n_md is not available")
        cls.sfs = DemoSfs()
        cls.sfs.bill_xml = BILL_XML
        cls.classPatch(efactura_client.requests, "post", cls.sfs)
        cls.activate_ro_lang()
        cls.force_light_theme()
        cls._create_company()
        cls._create_documents()
        cls.env.flush_all()

    @classmethod
    def _create_company(cls):
        country = cls.env.ref("base.md")
        currency = cls.env.ref("base.MDL")
        currency.active = True
        cls.company = cls.env["res.company"].create(
            {
                "name": "Exemplu Distribuție SRL",
                "country_id": country.id,
                "currency_id": currency.id,
                "vat": COMPANY_IDNO,
                "street": "bd. Exemplu 1",
                "city": "Chișinău",
                "zip": "MD-2001",
                "phone": "+373 22 000 000",
                "email": "office@example.com",
            }
        )
        admin = cls.env.ref("base.user_admin")
        admin.write(
            {
                "company_ids": [Command.set(cls.company.ids)],
                "company_id": cls.company.id,
                "group_ids": [
                    Command.link(cls.env.ref(f"account.group_account_{name}").id)
                    for name in ("readonly", "user", "manager")
                ],
            }
        )
        cls.env = cls.env(context={**cls.env.context, "allowed_company_ids": cls.company.ids})
        cls.company = cls.company.with_env(cls.env)
        cls.env["account.chart.template"].try_loading("md", company=cls.company, install_demo=False)
        cls.company.write(
            {
                "external_report_layout_id": cls.env.ref("web.external_layout_standard").id,
                "l10n_md_efactura_enabled": True,
                "l10n_md_efactura_username": "api-exemplu",
                "l10n_md_efactura_password": "parola-demo",
            }
        )
        # these positions of l10n_md have no country, so they would match every partner
        cls.env["account.fiscal.position"].search([("company_id", "=", cls.company.id)]).auto_apply = False
        # l10n_md does not set them on 20.0: its template still has the property names of 19.0
        chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.company.receivable_account_id = chart.ref("pcg_221")
        cls.company.payable_account_id = chart.ref("pcg_521")
        cls.company.partner_id.l10n_md_vat_code = "0000018"
        cls.env["res.partner.bank"].create(
            {
                "account_number": "MD21EXMM0000000000012345",
                "partner_id": cls.company.partner_id.id,
                "allow_out_payment": True,
            }
        )

    @classmethod
    def _create_documents(cls):
        partner = {
            "country_id": cls.env.ref("base.md").id,
            "lang": "ro_RO",
            "invoice_sending_method": "manual",
        }
        cls.buyer, cls.incomplete_buyer = cls.env["res.partner"].create(
            [
                {
                    **partner,
                    "name": "Client Exemplu SRL",
                    "vat": BUYER_IDNO,
                    "l10n_md_vat_code": "0000029",
                    "street": "str. Independenței 7",
                    "city": "Bălți",
                },
                {**partner, "name": "Client Incomplet SRL", "street": "str. Gării 12"},
            ]
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Servicii de mentenanță", "default_code": "MENT", "type": "service", "list_price": 1500}
        )

        cls.ready = cls._create_invoice()
        cls.sent = cls._create_invoice()
        cls.sent._l10n_md_efactura_send()

        cls.signed = cls._create_invoice()
        cls.signed._l10n_md_efactura_send()
        cls._update(cls.signed, "000000101", "7")

        cls.rejected = cls._create_invoice()
        cls.rejected._l10n_md_efactura_send()

        cls.to_check = cls._create_invoice()
        cls.sfs.post_error = requests.ReadTimeout()
        cls.to_check._l10n_md_efactura_send()
        cls.sfs.post_error = None

        cls.incomplete = cls._create_invoice(cls.incomplete_buyer)
        # a bill entered by hand, so that the list is not empty before the first fetch
        supplier = cls.env["res.partner"].create({**partner, "name": "Transport Exemplu SRL"})
        cls.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": supplier.id,
                "invoice_date": "2026-12-08",
                "invoice_date_due": "2027-01-07",
                "date": "2026-12-08",
                "ref": "TR-118",
                "invoice_line_ids": [Command.create({"name": "Transport marfă", "price_unit": 1200})],
            }
        ).action_post()

    @classmethod
    def _create_invoice(cls, partner=None):
        invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": (partner or cls.buyer).id,
                "invoice_date": "2026-12-15",
                "invoice_date_due": "2027-01-14",
                "invoice_line_ids": [Command.create({"product_id": cls.product.id, "quantity": 2})],
            }
        )
        invoice.action_post()
        return invoice

    @classmethod
    def _update(cls, invoice, number, status, message=""):
        cls.sfs.invoices = [{"seria": "EAA", "number": number, "status": status, "message": message}]
        invoice.action_l10n_md_efactura_update()

    def _menu(self):
        """The main menu that holds the vendor menu: "Invoicing", or "Accounting" with the Enterprise app."""
        menu = self.env.ref("account.menu_finance_payables")
        while menu.parent_id:
            menu = menu.parent_id
        return menu.id

    def _form(self, move, name, **values):
        action = "account.action_move_out_invoice" if move.is_sale_document() else "account.action_move_in_invoice"
        return {
            "url": f"action={self.env.ref(action).id}&id={move.id}&model=account.move&view_type=form"
            f"&menu_id={self._menu()}",
            "name": name,
            "wait": ".o_form_view",
            **values,
        }

    def _shots(self):
        menu = self._menu()
        bills = f"action={self.env.ref('account.action_move_in_invoice').id}&view_type=list&menu_id={menu}"
        settings = self.env.ref("account.action_account_config").id
        return [
            {
                "url": f"action={settings}&menu_id={menu}",
                "name": "01_configurare_conexiune.png",
                "wait": "div[name='l10n_md_efactura_username']",
                "eval": """async () => {
                    const block = document.querySelector("div[name='l10n_md_efactura_enabled']").closest(".o_settings_container");
                    document.querySelector("button[name='action_l10n_md_efactura_test']").click();
                    %s
                    (block.previousElementSibling || block).scrollIntoView({ block: "start" });
                }"""
                % (WAIT % 2500),
                "highlight": [
                    "div[name='l10n_md_efactura_enabled']",
                    "div[name='l10n_md_efactura_username']",
                    "div[name='l10n_md_efactura_password']",
                    "button[name='action_l10n_md_efactura_test']",
                ],
                "settle": 500,
            },
            {
                "url": f"id={self.buyer.id}&model=res.partner&view_type=form&menu_id={menu}",
                "name": "02_partener_cod_tva.png",
                "wait": ".o_form_view",
                "eval": click("button.nav-link[name='accounting']"),
                "highlight": ["div[name='vat']", "div[name='l10n_md_vat_code']"],
            },
            self._form(
                self.ready,
                "03_trimitere_factura.png",
                click_btn=SEND,
                wait_after=".modal .o_form_view",
                highlight=[".modal div[name='extra_edi_checkboxes']", MODAL_SEND],
            ),
            self._form(
                self.sent,
                "04_ciorna_in_efactura.png",
                eval=click(TAB),
                highlight=["div[name='l10n_md_efactura_state']", "div[name='l10n_md_efactura_xml']"],
            ),
            self._form(
                self.signed,
                "05_stare_serie_numar.png",
                eval=click(TAB),
                highlight=[
                    "div[name='l10n_md_efactura_state']",
                    "div[name='l10n_md_efactura_number']",
                    "button[name='action_l10n_md_efactura_update']",
                ],
            ),
            {
                "url": bills,
                "name": "06_meniu_preluare.png",
                "wait": ".o_list_view, .o_kanban_view, .o_view_nocontent",
                "eval": click(PAYABLES),
                "highlight": FETCH,
            },
            {
                "url": bills,
                "name": "07_facturi_preluate.png",
                "wait": ".o_list_view, .o_kanban_view, .o_view_nocontent",
                "eval": click(PAYABLES, FETCH, pause=2000),
                "highlight": ".o_data_row:has-text('EBB')",
                "settle": 300,
            },
        ]

    def _bill_shots(self, bill):
        """The next screens need the bill created by the browser."""
        return [
            self._form(bill, "08_factura_furnizor_ciorna.png", highlight=["div[name='ref']"]),
            self._form(
                bill,
                "09_factura_furnizor_efactura.png",
                eval=click(TAB),
                highlight=["div[name='l10n_md_efactura_state']", "div[name='l10n_md_efactura_xml']"],
            ),
            self._form(bill, "10_factura_furnizor_nota.png", eval=click("button.nav-link[name='aml_tab']")),
            self._form(self.incomplete, "11_date_lipsa.png", click_btn=SEND, wait_after=".modal .o_form_view")
            | {"eval": click(MODAL_SEND, pause=4000)},
            self._form(
                self.to_check,
                "12_de_verificat.png",
                eval=click(TAB),
                highlight=[
                    "div[name='l10n_md_efactura_state']",
                    "button[name='action_l10n_md_efactura_update']",
                    "button[name='action_l10n_md_efactura_reset']",
                ],
            ),
            self._form(self.rejected, "13_refuzata_de_cumparator.png", eval=click(TAB), hide_chatter=False),
        ]

    def _capture(self, lang):
        # the reason of the refusal is written in the language of the user
        self._update(self.rejected.with_context(lang=lang), "000000102", "2", "Cantitate greșită la linia 1")
        # the invoice that the browser finds when it fetches the bills
        self.sfs.invoices = [{"seria": "EBB", "number": "000000201", "status": "7"}]
        self.env.flush_all()
        self.capture_screenshots(self._shots(), lang=lang)
        bill = self.env["account.move"].search([("l10n_md_efactura_seria", "=", "EBB")])
        self.assertEqual(len(bill), 1)
        self.capture_screenshots(self._bill_shots(bill), lang=lang)

    def test_capture_fise(self):
        self._capture("ro_RO")

    def test_capture_usage(self):
        self._capture("en_US")

    def test_capture_gif(self):
        self.sfs.invoices = [{"seria": "EAA", "number": "000000103", "status": "1"}]
        self.capture_gif(
            [
                {"goto": self._form(self.ready, "")["url"], "hold": 600},
                {"caption": "A posted invoice is ready to go to e-Factura", "hold": 1800},
                {"click": SEND, "wait_after": ".modal .o_form_view", "hold": 600},
                {"caption": "The Send window has the e-Factura option", "hold": 400},
                {"move": ".modal div[name='extra_edi_checkboxes']", "hold": 1800},
                {"click": MODAL_SEND, "wait_after": f".o_form_view:not(.modal *) {TAB}", "hold": 1000},
                {"caption": "The invoice is now an unsigned draft at SFS", "click": TAB, "hold": 2400},
                {"caption": "An authorised person signs it in the SFS portal", "hold": 2600},
                {"caption": "Odoo then reads the status and the fiscal number"},
                {"click": "button[name='action_l10n_md_efactura_update']", "hold": 1200},
                {"move": "div[name='l10n_md_efactura_number']", "hold": 2800},
                {"caption": "", "hide_cursor": True, "hold": 600},
            ],
            lang="en_US",
        )

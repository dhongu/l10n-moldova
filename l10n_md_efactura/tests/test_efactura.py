# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).

from html import escape
from unittest.mock import patch

import requests

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from ..efactura_client import NS_MODEL, NS_SERVICE, NS_SOAP, find, parse_xml, text

SUPPLIER_IDNO = "1002600001257"
BUYER_IDNO = "1002600004030"

BILL_XML = f"""<Documents><Document><SupplierInfo>
    <IssuedDate>2026-12-01T00:00:00Z</IssuedDate>
    <Supplier IDNO="{BUYER_IDNO}" Title="Furnizor SRL" Address="Chisinau" CodTVA="0600001"/>
    <Buyer IDNO="{SUPPLIER_IDNO}" Title="Company"/>
    <Merchandises>
        <Row Code="1" Name="Paper" UnitOfMeasure="buc" Quantity="4" UnitPriceWithoutTVA="25.00"
             TotalPriceWithoutTVA="100.00" TVA="20" TotalTVA="20.00" TotalPrice="120.00"/>
    </Merchandises>
</SupplierInfo></Document></Documents>"""


class FakeSfs:
    """Answers `requests.post` as the SFS service does and keeps the requests."""

    def __init__(self):
        self.calls = []
        self.invoices = []  # {"seria", "number", "status", "message"}
        self.bill_xml = BILL_XML
        self.post_error = None
        self.post_answer = "<a:Status>2</a:Status><a:TotalInvoicesPosted>1</a:TotalInvoicesPosted>"

    def count(self, operation):
        return sum(name == operation for name, _request in self.calls)

    def __call__(self, url, data=None, headers=None, timeout=None):
        request = parse_xml(data)
        operation = headers["SOAPAction"].strip('"').rsplit("/", 1)[1]
        self.calls.append((operation, request))
        return self._response(getattr(self, operation)(request), operation)

    def _response(self, body, operation, status=200):
        response = requests.Response()
        response.status_code = status
        response._content = (
            f'<s:Envelope xmlns:s="{NS_SOAP}"><s:Body><{operation}Response xmlns="{NS_SERVICE}">'
            f'<{operation}Result xmlns:a="{NS_MODEL}">{body}</{operation}Result>'
            f"</{operation}Response></s:Body></s:Envelope>"
        ).encode()
        return response

    def PostInvoices(self, request):
        if self.post_error:
            raise self.post_error
        return self.post_answer

    def SearchInvoices(self, request):
        parameters = find(request, "Parameters")
        status = text(parameters, "InvoiceStatus")
        found = "".join(
            f"<a:Invoice><a:Message>{invoice.get('message', '')}</a:Message><a:Number>{invoice['number']}</a:Number>"
            f"<a:Seria>{invoice['seria']}</a:Seria><a:InvoiceStatus>{invoice['status']}</a:InvoiceStatus></a:Invoice>"
            for invoice in self.invoices
            if status in ("", invoice["status"])
        )
        return f"<a:Status>2</a:Status><a:Results>{found}</a:Results>"

    def GetInvoicesBySeriaNumber(self, request):
        return (
            "<a:Status>2</a:Status><a:Results><a:XmlInvoice>"
            f"<a:XML>{escape(self.bill_xml)}</a:XML></a:XmlInvoice></a:Results>"
        )

    def GetTaxpayersInfo(self, request):
        return "<a:Status>2</a:Status><a:Result><a:Taxpayer><a:Name>Company SRL</a:Name></a:Taxpayer></a:Result>"


@tagged("post_install", "-at_install")
class TestEfactura(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        country = cls.env.ref("base.md")
        currency = cls.env.ref("base.MDL")
        currency.active = True
        cls.company.write(
            {
                "country_id": country.id,
                "account_fiscal_country_id": country.id,
                "currency_id": currency.id,
                "vat": SUPPLIER_IDNO,
                "street": "Stefan cel Mare 1",
                "city": "Chisinau",
                "l10n_md_efactura_enabled": True,
                "l10n_md_efactura_username": "api-user",
                "l10n_md_efactura_password": "s3cret",
            }
        )
        cls.env["res.partner.bank"].create(
            {
                "account_number": "MD24AG000225100013104168",
                "partner_id": cls.company.partner_id.id,
                "allow_out_payment": True,
            }
        )
        cls.buyer = cls.env["res.partner"].create(
            {
                "name": "Buyer & Co",
                "country_id": country.id,
                "vat": BUYER_IDNO,
                "street": "Puskin 2",
                "city": "Balti",
            }
        )
        group = cls.env["account.tax.group"].create({"name": "TVA", "country_id": country.id})
        cls.tax_sale, cls.tax_purchase = cls.env["account.tax"].create(
            [
                {
                    "name": f"TVA 20% {use}",
                    "amount": 20,
                    "type_tax_use": use,
                    "country_id": country.id,
                    "tax_group_id": group.id,
                }
                for use in ("sale", "purchase")
            ]
        )

    def setUp(self):
        super().setUp()
        self.sfs = FakeSfs()
        self.startPatcher(patch("odoo.addons.l10n_md_efactura.efactura_client.requests.post", self.sfs))

    def _invoice(self, **values):
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.buyer.id,
                "invoice_date": "2026-12-01",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Service",
                            "quantity": 3,
                            "price_unit": 100,
                            "discount": 10,
                            "tax_ids": [Command.set(self.tax_sale.ids)],
                        }
                    )
                ],
                **values,
            }
        )
        invoice.action_post()
        return invoice

    def _send(self, invoice):
        wizard = self.env["account.move.send.wizard"].with_context(active_model="account.move", active_ids=invoice.ids)
        wizard = wizard.create({"extra_edi_checkboxes": {"l10n_md_efactura": {"checked": True}}, "sending_methods": []})
        wizard.action_send_and_print()

    def test_send_draft(self):
        """A complete posted invoice becomes a draft in e-Factura and keeps its XML."""
        invoice = self._invoice()
        self._send(invoice)
        self.assertEqual(invoice.l10n_md_efactura_state, "draft")
        _operation, request = self.sfs.calls[-1]
        self.assertEqual(find(request, "Username").text, "api-user")
        content = find(request, "InvoicesXml").text
        self.assertEqual(invoice.l10n_md_efactura_xml.content.decode(), content)
        document = parse_xml(content)
        self.assertEqual(find(document, "Supplier").get("IDNO"), SUPPLIER_IDNO)
        self.assertEqual(find(document, "Buyer").get("Title"), "Buyer & Co")
        self.assertEqual(find(document, "id").text, invoice.l10n_md_efactura_uid)
        row = dict(find(document, "Row").attrib)
        self.assertEqual(
            row,
            row
            | {
                "Quantity": "3",
                "UnitPriceWithoutTVA": "90.00",
                "TotalPriceWithoutTVA": "270.00",
                "TVA": "20",
                "TotalTVA": "54.00",
                "TotalPrice": "324.00",
            },
        )

    def test_foreign_currency(self):
        """An invoice in another currency is sent with its amounts in MDL.

        Odoo 20 applies a rate from the day after its date."""
        euro = self.env.ref("base.EUR")
        euro.active = True
        self.env["res.currency.rate"].create(
            {"currency_id": euro.id, "company_id": self.company.id, "name": "2026-11-30", "inverse_company_rate": 20}
        )
        invoice = self._invoice(currency_id=euro.id)
        self.assertEqual((invoice.amount_total, invoice.amount_total_signed), (324, 6480))
        row = find(parse_xml(invoice._l10n_md_efactura_build_xml("id")), "Row")
        self.assertEqual(
            [row.get(name) for name in ("UnitPriceWithoutTVA", "TotalPriceWithoutTVA", "TotalTVA", "TotalPrice")],
            ["1800.00", "5400.00", "1080.00", "6480.00"],
        )

    def test_xml_label_and_bank(self):
        """The row has the product with its description; the bank account has the bank name and BIC."""
        self.company.partner_id.bank_ids.write({"bank_name": "Exemplu Bank", "bank_bic": "exmmmd2x"})
        product = self.env["product.product"].create(
            {"name": "Paper", "default_code": "P1", "description_sale": "80 g", "type": "consu"}
        )
        line = Command.create({"product_id": product.id, "price_unit": 10, "tax_ids": [Command.set(self.tax_sale.ids)]})
        invoice = self._invoice(invoice_line_ids=[line])
        document = parse_xml(invoice._l10n_md_efactura_build_xml("id"))
        self.assertEqual(find(document, "Row").get("Name"), "[P1] Paper\n80 g")
        self.assertEqual(
            dict(find(document, "BankAccount").attrib),
            {"Account": "MD24AG000225100013104168", "BranchTitle": "Exemplu Bank", "BranchCode": "EXMMMD2X"},
        )

    def test_idno(self):
        """Odoo stores any Tax ID of Moldova as typed; the module accepts only a valid IDNO."""
        for vat, idno in (
            (BUYER_IDNO, BUYER_IDNO),
            (f"MD{BUYER_IDNO}", BUYER_IDNO),
            ("1002600004031", False),  # wrong check digit
            ("0600001", False),
            (False, False),
        ):
            with self.subTest(vat=vat):
                self.buyer.vat = vat
                self.assertEqual(self.buyer.vat, vat)
                self.assertEqual(self.buyer._l10n_md_get_idno(), idno)
        self.buyer.vat = BUYER_IDNO
        contact = self.env["res.partner"].create({"name": "Contact", "parent_id": self.buyer.id})
        self.assertEqual(contact._l10n_md_get_idno(), BUYER_IDNO)
        # the validation of the other countries, once in `base_vat`, needs no other module
        with self.assertRaises(ValidationError):
            self.buyer.write({"country_id": self.env.ref("base.ro").id, "vat": "RO1234567890"})

    def test_request_field_order(self):
        """The service reads the elements in the order of its contract."""
        self._send(self._invoice())
        request = find(self.sfs.calls[-1][1], "request")
        names = [child.tag.rsplit("}", 1)[1] for child in request]
        self.assertEqual(names, ["RequestId", "ActorRole", "InvoicesXml", "InvoicesXmlStatus"])

    def test_missing_data(self):
        """Missing data is named and nothing is sent."""
        self.buyer.write({"vat": False, "city": False})
        self.company.partner_id.bank_ids.sudo().unlink()
        invoice = self._invoice()
        with self.assertRaises(UserError) as error:
            self._send(invoice)
        for expected in ("IDNO", "city", "bank account"):
            self.assertIn(expected, str(error.exception))
        self.assertFalse(self.sfs.calls)
        self.assertFalse(invoice.l10n_md_efactura_state)

    def test_signed_in_portal(self):
        """After the signature in the portal, the invoice shows its series, number and status."""
        invoice = self._invoice()
        self._send(invoice)
        self.sfs.invoices = [{"seria": "EAA", "number": "000004664", "status": "1"}]
        invoice.action_l10n_md_efactura_update()
        self.assertRecordValues(
            invoice,
            [
                {
                    "l10n_md_efactura_state": "supplier_signed",
                    "l10n_md_efactura_seria": "EAA",
                    "l10n_md_efactura_number": "000004664",
                    "show_reset_to_draft_button": False,
                }
            ],
        )
        with self.assertRaises(UserError):
            invoice.button_draft()
        self.assertTrue(invoice._l10n_md_efactura_send())
        self.assertEqual(self.sfs.count("PostInvoices"), 1)

    def test_rejected(self):
        """A rejected invoice has a note and can be sent again, with another identifier."""
        invoice = self._invoice()
        self._send(invoice)
        first_uid = invoice.l10n_md_efactura_uid
        self.sfs.invoices = [{"seria": "EAA", "number": "000004664", "status": "2", "message": "Wrong price"}]
        invoice.action_l10n_md_efactura_update()
        self.assertEqual(invoice.l10n_md_efactura_state, "rejected")
        self.assertIn("Wrong price", "".join(invoice.message_ids.mapped("body")))
        self.assertFalse(invoice._l10n_md_efactura_send())
        self.assertEqual(invoice.l10n_md_efactura_state, "draft")
        self.assertNotEqual(invoice.l10n_md_efactura_uid, first_uid)
        self.assertFalse(invoice.l10n_md_efactura_number)

    def test_resend_refused(self):
        """When the new attempt is refused, the rejected invoice keeps its identification."""
        invoice = self._invoice()
        self._send(invoice)
        self.sfs.invoices = [{"seria": "EAA", "number": "000004664", "status": "2"}]
        invoice.action_l10n_md_efactura_update()
        names = ["state", "seria", "number", "uid"]
        before = [invoice[f"l10n_md_efactura_{name}"] for name in names]
        xml_before = invoice.l10n_md_efactura_xml.content
        self.assertTrue(all(before) and xml_before)
        self.sfs.post_answer = "<a:Status>3</a:Status>"
        self.assertTrue(invoice._l10n_md_efactura_send())
        invoice.invalidate_recordset()
        self.assertEqual([invoice[f"l10n_md_efactura_{name}"] for name in names], before)
        self.assertEqual(invoice.l10n_md_efactura_xml.content, xml_before)

    def test_timeout_registered(self):
        """A lost answer does not lead to a second invoice, when SFS has the first one."""
        invoice = self._invoice()
        self.sfs.post_error = requests.ReadTimeout()
        self.assertTrue(invoice._l10n_md_efactura_send())
        self.assertEqual(invoice.l10n_md_efactura_state, "to_check")
        self.sfs.post_error = None
        self.sfs.invoices = [{"seria": "", "number": "", "status": "0"}]
        self.assertFalse(invoice._l10n_md_efactura_send())
        self.assertEqual(invoice.l10n_md_efactura_state, "draft")
        self.assertEqual(self.sfs.count("PostInvoices"), 1)

    def test_timeout_absent(self):
        """After a lost answer the invoice is sent again only when no status of SFS has it."""
        invoice = self._invoice()
        self.sfs.post_error = requests.ReadTimeout()
        invoice._l10n_md_efactura_send()
        self.sfs.post_error = None
        self.assertFalse(invoice._l10n_md_efactura_send())
        self.assertEqual(self.sfs.count("SearchInvoices"), 10)
        self.assertEqual(self.sfs.count("PostInvoices"), 2)
        self.assertEqual(invoice.l10n_md_efactura_state, "draft")

    def test_refused_by_service(self):
        """An invoice refused by the service is not marked as sent."""
        invoice = self._invoice()
        self.sfs.post_answer = "<a:Status>3</a:Status><a:ErrorMessage>XML incorect</a:ErrorMessage>"
        self.assertIn("XML incorect", invoice._l10n_md_efactura_send()[0])
        self.assertFalse(invoice.l10n_md_efactura_state)

    def test_connection(self):
        """The connection test reads the company and explains wrong credentials."""
        settings = self.env["res.config.settings"].create({})
        action = settings.action_l10n_md_efactura_test()
        self.assertIn("Company SRL", action["params"]["message"])

        response = requests.Response()
        response.status_code = 500
        response._content = (
            f'<s:Envelope xmlns:s="{NS_SOAP}"><s:Body><s:Fault><faultcode>a:FailedAuthentication</faultcode>'
            "<faultstring>s3cret</faultstring></s:Fault></s:Body></s:Envelope>"
        ).encode()
        with (
            patch("odoo.addons.l10n_md_efactura.efactura_client.requests.post", return_value=response),
            self.assertRaises(UserError) as error,
        ):
            settings.action_l10n_md_efactura_test()
        self.assertIn("password", str(error.exception))
        self.assertNotIn("s3cret", str(error.exception))

    def test_not_offered(self):
        """Other countries and credit notes do not have the e-Factura option."""
        applicable = self.env["account.move.send"]._is_l10n_md_efactura_applicable
        invoice = self._invoice()
        self.assertTrue(applicable(invoice))
        self.assertFalse(applicable(self._invoice(move_type="out_refund")))
        self.company.l10n_md_efactura_enabled = False
        self.assertFalse(applicable(invoice))
        self.company.l10n_md_efactura_enabled = True
        self.company.account_fiscal_country_id = self.env.ref("base.ro")
        self.assertFalse(applicable(invoice))

    def test_reset(self):
        """An invoice deleted in the portal is reset by hand; a signed one is not."""
        invoice = self._invoice()
        self._send(invoice)
        self.env.user.group_ids += self.env.ref("account.group_account_manager")
        invoice.action_l10n_md_efactura_reset()
        self.assertFalse(invoice.l10n_md_efactura_state)
        invoice.l10n_md_efactura_state = "sent"
        with self.assertRaises(UserError):
            invoice.action_l10n_md_efactura_reset()

    def test_fetch_bill(self):
        """An invoice from a supplier becomes one draft bill, however many times it is fetched."""
        self.buyer.unlink()
        self.sfs.invoices = [{"seria": "EBB", "number": "000000010", "status": "7"}]
        for _attempt in range(2):
            self.env["account.move"].action_l10n_md_efactura_fetch()
        bill = self.env["account.move"].search([("l10n_md_efactura_seria", "=", "EBB")])
        self.assertRecordValues(
            bill,
            [
                {
                    "move_type": "in_invoice",
                    "state": "draft",
                    "ref": "EBB 000000010",
                    "amount_untaxed": 100,
                    "amount_total": 120,
                    "l10n_md_efactura_state": "sent",
                }
            ],
        )
        self.assertEqual(bill.invoice_line_ids.tax_ids, self.tax_purchase)
        self.assertEqual(bill.partner_id.vat, BUYER_IDNO)
        self.assertEqual(bill.partner_id.name, "Furnizor SRL")
        self.assertTrue(bill.partner_id.is_company)
        self.assertIn("Furnizor SRL", bill.l10n_md_efactura_xml.content.decode())
        self.assertTrue(self.company.l10n_md_efactura_last_fetch)

    def test_fetch_unknown_vat(self):
        """A line whose VAT is not known in Odoo has no tax, and the bill says so."""
        self.sfs.bill_xml = BILL_XML.replace('TVA="20"', 'TVA="-"')
        self.sfs.invoices = [{"seria": "EBB", "number": "000000011", "status": "7"}]
        bills, errors = self.env["account.move"]._l10n_md_efactura_fetch_bills(self.company)
        self.assertFalse(errors)
        self.assertEqual(bills.partner_id, self.buyer)
        self.assertFalse(bills.invoice_line_ids.tax_ids)
        self.assertIn("Paper", "".join(bills.message_ids.mapped("body")))

    @mute_logger("odoo.addons.l10n_md_efactura.models.account_move")
    def test_fetch_error(self):
        """An invoice that cannot be read is reported and the period stays open."""
        self.sfs.bill_xml = "<Documents/>"
        self.sfs.invoices = [{"seria": "EBB", "number": "000000012", "status": "7"}]
        bills, errors = self.env["account.move"]._l10n_md_efactura_fetch_bills(self.company)
        self.assertFalse(bills)
        self.assertIn("EBB 000000012", errors[0])
        self.assertFalse(self.company.l10n_md_efactura_last_fetch)

    def test_cron(self):
        """The scheduled action updates the sent invoices of the companies that use e-Factura."""
        invoice = self._invoice()
        self._send(invoice)
        self.sfs.invoices = [{"seria": "EAA", "number": "000004664", "status": "3"}]
        with patch.object(self.env.registry["ir.cron"], "_commit_progress", return_value=1):
            self.env["account.move"]._cron_l10n_md_efactura()
        self.assertEqual(invoice.l10n_md_efactura_state, "accepted")

    @mute_logger("odoo.addons.l10n_md_efactura.models.account_move")
    def test_cron_service_unavailable(self):
        """When the service does not answer, the scheduled action stops after the first call."""
        invoices = self._invoice() + self._invoice()
        for invoice in invoices:
            self._send(invoice)
        with (
            patch.object(self.env.registry["ir.cron"], "_commit_progress", return_value=1),
            patch.object(
                self.env.registry["account.move"], "_l10n_md_efactura_fetch_bills", side_effect=AssertionError
            ),
            patch(
                "odoo.addons.l10n_md_efactura.efactura_client.requests.post", side_effect=requests.ReadTimeout
            ) as post,
        ):
            self.env["account.move"]._cron_l10n_md_efactura()
        self.assertEqual(post.call_count, 1)
        self.assertEqual(set(invoices.mapped("l10n_md_efactura_state")), {"draft"})

    def test_search_known_status(self):
        """The search starts with the known status and skips the drafts for a signed invoice."""
        invoice = self._invoice()
        invoice.write({"l10n_md_efactura_state": "sent", "l10n_md_efactura_number": "1"})
        self.assertFalse(invoice._l10n_md_efactura_find(self.company._l10n_md_efactura_get_client()))
        statuses = [text(find(request, "Parameters"), "InvoiceStatus") for _name, request in self.sfs.calls]
        self.assertEqual(statuses[:2], ["", "7"])
        self.assertNotIn("0", statuses)

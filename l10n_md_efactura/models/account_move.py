# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
import base64
import logging
import uuid
from datetime import timedelta

from dateutil.parser import isoparse
from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_round

from ..efactura_client import ROLE_BUYER, ROLE_SUPPLIER, EfacturaError, find, parse_xml, text

_logger = logging.getLogger(__name__)

# status codes of the SFS integration guide
SFS_STATUS = {
    "0": "draft",
    "1": "supplier_signed",
    "2": "rejected",
    "3": "accepted",
    "5": "cancelled",
    "6": "archived",
    "7": "sent",
    "8": "buyer_signed",
    "10": "transported",
}
RESENDABLE_STATES = (False, "rejected", "cancelled")
FINAL_STATES = ("rejected", "cancelled", "archived", "transported")
RECEIVED_STATUSES = ("1", "7", "3", "8", "10")
FOLLOW_UP_DAYS = 90
FIRST_FETCH_DAYS = 30
FETCH_OVERLAP_DAYS = 3


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_md_efactura_state = fields.Selection(
        selection=[
            ("to_check", "To be checked"),
            ("draft", "Draft in e-Factura"),
            ("supplier_signed", "Signed by supplier"),
            ("sent", "Sent to buyer"),
            ("accepted", "Accepted by buyer"),
            ("buyer_signed", "Signed by buyer"),
            ("transported", "Transported"),
            ("rejected", "Rejected by buyer"),
            ("cancelled", "Cancelled by supplier"),
            ("archived", "Archived"),
        ],
        string="e-Factura Status",
        copy=False,
        readonly=True,
        tracking=True,
    )
    l10n_md_efactura_seria = fields.Char(string="Fiscal Series", copy=False, readonly=True)
    l10n_md_efactura_number = fields.Char(string="Fiscal Number", copy=False, readonly=True)
    l10n_md_efactura_uid = fields.Char(
        string="e-Factura Request ID",
        copy=False,
        readonly=True,
        help="Identifier written in the invoice sent to e-Factura. The invoice is searched there by it.",
    )
    l10n_md_efactura_xml = fields.Binary(string="e-Factura XML", copy=False, readonly=True, attachment=True)
    l10n_md_efactura_xml_name = fields.Char(string="e-Factura File Name", compute="_compute_l10n_md_efactura_xml_name")

    @api.depends("l10n_md_efactura_seria", "l10n_md_efactura_number", "name")
    def _compute_l10n_md_efactura_xml_name(self):
        for move in self:
            number = f"{move.l10n_md_efactura_seria or ''}{move.l10n_md_efactura_number or ''}" or move.name or "draft"
            move.l10n_md_efactura_xml_name = f"efactura_{number.replace('/', '_')}.xml"

    # ------------------------------------------------------------ reset to draft

    def _l10n_md_efactura_is_locked(self):
        self.ensure_one()
        return self.move_type == "out_invoice" and self.l10n_md_efactura_state not in RESENDABLE_STATES

    def _l10n_md_efactura_can_send(self):
        self.ensure_one()
        return self.l10n_md_efactura_state in (*RESENDABLE_STATES, "to_check")

    @api.depends("l10n_md_efactura_state")
    def _compute_show_reset_to_draft_button(self):
        # EXTENDS 'account'
        res = super()._compute_show_reset_to_draft_button()
        for move in self:
            if move._l10n_md_efactura_is_locked():
                move.show_reset_to_draft_button = False
        return res

    def button_draft(self):
        # EXTENDS 'account'
        for move in self:
            if move._l10n_md_efactura_is_locked():
                raise UserError(
                    self.env._("Invoice %s is active in e-Factura. Cancel it in the SFS portal first.", move.name)
                )
        return super().button_draft()

    # ------------------------------------------------------------------- sending

    def _l10n_md_efactura_get_errors(self):
        """Missing data, checked before anything is sent."""
        self.ensure_one()
        errors = []
        if self.company_currency_id.name != "MDL":
            errors.append(self.env._("The currency of the company must be MDL."))
        for partner in (self.company_id.partner_id, self.commercial_partner_id):
            if not partner._l10n_md_get_idno():
                errors.append(self.env._("%s: the Tax ID is missing or is not a valid IDNO.", partner.display_name))
            if not partner.street or not partner.city:
                errors.append(self.env._("%s: the street and the city are required.", partner.display_name))
        if not self._l10n_md_efactura_get_supplier_bank():
            errors.append(self.env._("%s: the bank account is missing.", self.company_id.display_name))
        for line in self.invoice_line_ids.filtered(lambda line: line.display_type == "product"):
            if len(line.tax_ids) != 1 or line.tax_ids.amount_type != "percent":
                errors.append(
                    self.env._("Line “%s” must have exactly one percentage VAT.", line.name or line.product_id.name)
                )
            if not line.quantity:
                errors.append(self.env._("Line “%s” has no quantity.", line.name or line.product_id.name))
        return errors

    def _l10n_md_efactura_get_supplier_bank(self):
        return self.partner_bank_id or self.company_id.partner_id.bank_ids[:1]

    def _l10n_md_efactura_build_xml(self, external_id):
        self.ensure_one()

        def add_party(parent, tag, partner, bank):
            values = {
                "IDNO": partner._l10n_md_get_idno(),
                "Title": partner.name,
                "Address": ", ".join(filter(None, (partner.street, partner.street2, partner.city))),
            }
            if partner.l10n_md_vat_code:
                values["CodTVA"] = partner.l10n_md_vat_code
            node = etree.SubElement(parent, tag, values)
            if bank:
                account = {"Account": bank.sanitized_acc_number or bank.acc_number}
                if bank.bank_id:
                    account["BranchTitle"] = bank.bank_id.name
                    account["BranchCode"] = bank.bank_id.bic or ""
                etree.SubElement(node, "BankAccount", account)

        def amount(value, digits=2):
            return f"{float_round(value, precision_digits=digits) + 0.0:.{digits}f}"

        root = etree.Element("Documents")
        document = etree.SubElement(root, "Document")
        info = etree.SubElement(document, "SupplierInfo")
        delivery_date = self.delivery_date or self.invoice_date
        etree.SubElement(info, "DeliveryDate").text = f"{delivery_date}T00:00:00.000Z"
        customer = self.commercial_partner_id
        add_party(info, "Supplier", self.company_id.partner_id, self._l10n_md_efactura_get_supplier_bank())
        add_party(info, "Buyer", customer, customer.bank_ids[:1])

        rows = etree.SubElement(info, "Merchandises")
        base_lines, _tax_lines = self._get_rounded_base_and_tax_lines()
        for index, base_line in enumerate(base_lines, start=1):
            # amounts in the currency of the company (MDL); those of the invoice end in `_currency`
            details = base_line["tax_details"]
            line = base_line["record"]
            quantity = base_line["quantity"]
            untaxed = details["total_excluded"] + details["delta_total_excluded"]
            vat = sum(tax_data["tax_amount"] for tax_data in details["taxes_data"])
            etree.SubElement(
                rows,
                "Row",
                {
                    "Code": line.product_id.default_code or str(index),
                    "Name": line.name or line.product_id.name or "",
                    "UnitOfMeasure": line.product_uom_id.name or "",
                    "Quantity": f"{float_round(quantity, precision_digits=6):.6f}".rstrip("0").rstrip("."),
                    "UnitPriceWithoutTVA": amount(untaxed / quantity),
                    "TotalPriceWithoutTVA": amount(untaxed),
                    "TVA": f"{base_line['tax_ids'].amount:g}",
                    "TotalTVA": amount(vat),
                    "TotalPrice": amount(untaxed + vat),
                },
            )
        additional = etree.SubElement(document, "AdditionalInformation")
        etree.SubElement(additional, "id").text = external_id
        return etree.tostring(root, encoding="unicode")

    def _l10n_md_efactura_send(self, can_commit=False):
        """Send the invoice as an unsigned draft. Return the list of errors.

        The invoice is "To be checked" before the call and stays so if the answer is lost, because
        SFS may have registered it. It is sent again only if SFS does not find it.
        """
        self.ensure_one()
        if not self._l10n_md_efactura_can_send():
            return [self.env._("The invoice is already active in e-Factura.")]
        if errors := self._l10n_md_efactura_get_errors():
            return errors
        try:
            client = self.company_id._l10n_md_efactura_get_client()
            if self.l10n_md_efactura_state == "to_check" and self._l10n_md_efactura_update_status(client):
                return []
        except UserError as error:
            return [str(error)]
        except EfacturaError as error:
            return [str(error)]

        # put back if SFS refuses the new attempt: they identify the rejected or cancelled invoice
        move = self.with_context(bin_size=False)
        previous = {
            name: move[name]
            for name in (
                "l10n_md_efactura_state",
                "l10n_md_efactura_uid",
                "l10n_md_efactura_seria",
                "l10n_md_efactura_number",
                "l10n_md_efactura_xml",
            )
        }
        if previous["l10n_md_efactura_state"] == "to_check":
            previous["l10n_md_efactura_state"] = False
        external_id = str(uuid.uuid4())
        content = self._l10n_md_efactura_build_xml(external_id)
        self.write(
            {
                "l10n_md_efactura_state": "to_check",
                "l10n_md_efactura_uid": external_id,
                "l10n_md_efactura_seria": False,
                "l10n_md_efactura_number": False,
                "l10n_md_efactura_xml": base64.b64encode(content.encode()),
            }
        )
        if can_commit:
            self.env.cr.commit()  # pylint: disable=invalid-commit
        errors = []
        try:
            client.post_invoice(content)
            self.l10n_md_efactura_state = "draft"
        except EfacturaError as error:
            errors.append(str(error))
            if error.ambiguous:
                errors.append(self.env._("The invoice may be registered. Update its status before you send it again."))
            else:
                self.write(previous)
        if can_commit:
            self.env.cr.commit()  # pylint: disable=invalid-commit
        return errors

    # -------------------------------------------------------------------- status

    def _l10n_md_efactura_find(self, client):
        """Search the invoice in SFS. The first search has no status; then each status is tried,
        because the guide does not say what a search without status returns.

        The known status comes first. „Draft” is skipped for a signed invoice, but an invoice „To be
        checked” is searched everywhere, because it is sent again when it is not found."""
        self.ensure_one()
        if self.l10n_md_efactura_number:
            criteria = {"seria": self.l10n_md_efactura_seria, "number": self.l10n_md_efactura_number}
        else:
            criteria = {"external_id": self.l10n_md_efactura_uid}
        state = self.l10n_md_efactura_state
        statuses = sorted(SFS_STATUS, key=lambda status: SFS_STATUS[status] != state)
        if state not in ("to_check", "draft"):
            statuses.remove("0")
        for status in (None, *statuses):
            if found := client.search(ROLE_SUPPLIER, status=status, **criteria):
                return found[0]
        return None

    def _l10n_md_efactura_update_status(self, client):
        """Return whether SFS knows the invoice."""
        self.ensure_one()
        found = self._l10n_md_efactura_find(client)
        if not found:
            return False
        state = SFS_STATUS.get(found["status"])
        if not state:
            raise EfacturaError(self.env._("Unknown e-Factura status: %s", found["status"]))
        if state == "rejected" and self.l10n_md_efactura_state != "rejected":
            message = self.env._("The buyer rejected the invoice in e-Factura. %s", found["message"])
            self.message_post(body=message)
        self.write(
            {
                "l10n_md_efactura_state": state,
                "l10n_md_efactura_seria": found["seria"] or self.l10n_md_efactura_seria,
                "l10n_md_efactura_number": found["number"] or self.l10n_md_efactura_number,
            }
        )
        return True

    def action_l10n_md_efactura_update(self):
        for move in self.filtered(lambda move: move.move_type == "out_invoice" and move.l10n_md_efactura_state):
            try:
                found = move._l10n_md_efactura_update_status(move.company_id._l10n_md_efactura_get_client())
            except EfacturaError as error:
                raise UserError(str(error)) from error
            if not found:
                raise UserError(self.env._("e-Factura does not find the invoice %s.", move.name))

    def action_l10n_md_efactura_reset(self):
        """For an invoice deleted in the portal: only a person can confirm that it is not there."""
        self.ensure_one()
        if not self.env.user.has_group("account.group_account_manager"):
            raise UserError(self.env._("Only an accounting administrator can reset the e-Factura status."))
        if self.l10n_md_efactura_state not in ("to_check", "draft"):
            raise UserError(self.env._("Only an unsigned invoice can be reset."))
        self.message_post(body=self.env._("The e-Factura status was reset by hand."))
        self.write(
            {
                "l10n_md_efactura_state": False,
                "l10n_md_efactura_seria": False,
                "l10n_md_efactura_number": False,
                "l10n_md_efactura_uid": False,
            }
        )

    # -------------------------------------------------------------- vendor bills

    @api.model
    def _l10n_md_efactura_fetch_bills(self, company):
        """Create a draft bill for each new invoice received by the company. Return (bills, errors)."""
        client = company._l10n_md_efactura_get_client()
        moves = self.with_company(company)
        today = fields.Date.context_today(self)
        last = company.l10n_md_efactura_last_fetch
        start = last - timedelta(days=FETCH_OVERLAP_DAYS) if last else today - timedelta(days=FIRST_FETCH_DAYS)
        bills, errors = moves.browse(), []
        for status in RECEIVED_STATUSES:
            for found in client.search(ROLE_BUYER, status=status, registered=(start, today)):
                domain = [
                    ("company_id", "=", company.id),
                    ("move_type", "in", ("in_invoice", "in_refund")),
                    ("l10n_md_efactura_seria", "=", found["seria"]),
                    ("l10n_md_efactura_number", "=", found["number"]),
                ]
                if known := moves.search(domain, limit=1):
                    if known.l10n_md_efactura_state != SFS_STATUS[status]:
                        known.l10n_md_efactura_state = SFS_STATUS[status]
                    continue
                label = f"{found['seria']} {found['number']}"
                try:
                    content = client.get_invoice_xml(found["seria"], found["number"])
                    with self.env.cr.savepoint():
                        bills |= moves._l10n_md_efactura_create_bill(company, content, found, SFS_STATUS[status])
                except (EfacturaError, UserError, ValueError, etree.XMLSyntaxError) as error:
                    _logger.warning("e-Factura: invoice %s was not imported: %s", label, error)
                    errors.append(f"{label}: {error}")
        if not errors:
            # with errors the period stays open, so that the next fetch tries again
            company.sudo().l10n_md_efactura_last_fetch = today
        return bills, errors

    @api.model
    def _l10n_md_efactura_create_bill(self, company, content, found, state):
        info = find(parse_xml(f"<root>{etree.tostring(parse_xml(content), encoding='unicode')}</root>"), "SupplierInfo")
        supplier = find(info, "Supplier") if info is not None else None
        if supplier is None:
            raise UserError(self.env._("The invoice received from e-Factura has no supplier."))

        notes = []
        lines = []
        total = 0.0
        for row in info.iterfind(".//{*}Merchandises/{*}Row"):
            quantity = float(row.get("Quantity") or 1) or 1
            untaxed = float(row.get("TotalPriceWithoutTVA") or 0)
            total += float(row.get("TotalPrice") or 0)
            tax = self._l10n_md_efactura_get_purchase_tax(company, row.get("TVA"))
            if not tax:
                notes.append(
                    self.env._(
                        "No purchase VAT for “%(rate)s”: line “%(line)s”.", rate=row.get("TVA"), line=row.get("Name")
                    )
                )
            lines.append((row.get("Name"), quantity, untaxed / quantity, tax))
        if not lines:
            raise UserError(self.env._("The invoice received from e-Factura has no lines."))

        sign = -1 if total < 0 else 1
        date = text(info, "IssuedDate") or text(info, "DeliveryDate")
        bill = self.create(
            {
                "move_type": "in_refund" if sign < 0 else "in_invoice",
                "company_id": company.id,
                "partner_id": self._l10n_md_efactura_get_supplier(supplier).id,
                "currency_id": company.currency_id.id,
                "invoice_date": isoparse(date).date() if date else False,
                "ref": f"{found['seria']} {found['number']}",
                "l10n_md_efactura_state": state,
                "l10n_md_efactura_seria": found["seria"],
                "l10n_md_efactura_number": found["number"],
                "l10n_md_efactura_xml": base64.b64encode(content.encode()),
                "invoice_line_ids": [
                    fields.Command.create(
                        {
                            "name": name,
                            "quantity": sign * quantity,
                            "price_unit": price,
                            "tax_ids": [fields.Command.set(tax.ids)],
                        }
                    )
                    for name, quantity, price, tax in lines
                ],
            }
        )
        if company.currency_id.compare_amounts(bill.amount_total, abs(total)):
            notes.append(
                self.env._(
                    "The total in e-Factura is %(sfs)s, in Odoo %(odoo)s.", sfs=abs(total), odoo=bill.amount_total
                )
            )
        for note in notes:
            bill.message_post(body=note)
        return bill

    @api.model
    def _l10n_md_efactura_get_purchase_tax(self, company, rate):
        try:
            amount = float(rate)
        except (TypeError, ValueError):
            return self.env["account.tax"]
        return self.env["account.tax"].search(
            [
                *self.env["account.tax"]._check_company_domain(company),
                ("type_tax_use", "=", "purchase"),
                ("amount_type", "=", "percent"),
                ("amount", "=", amount),
                ("price_include", "=", False),
            ],
            limit=1,
        )

    @api.model
    def _l10n_md_efactura_get_supplier(self, node):
        partners = self.env["res.partner"]
        idno = node.get("IDNO")
        if not idno:
            raise UserError(self.env._("The supplier received from e-Factura has no IDNO."))
        partner = partners.search(
            [
                ("vat", "in", (idno, f"MD{idno}")),
                ("parent_id", "=", False),
                ("company_id", "in", (False, self.env.company.id)),
            ],
            limit=1,
        )
        return partner or partners.create(
            {
                "name": node.get("Title") or idno,
                "vat": idno,
                "street": node.get("Address"),
                "country_id": self.env.ref("base.md").id,
                "l10n_md_vat_code": node.get("CodTVA"),
                "is_company": True,
            }
        )

    @api.model
    def action_l10n_md_efactura_fetch(self):
        company = self.env.company
        if not company._l10n_md_efactura_is_active():
            raise UserError(self.env._("e-Factura is not active for %s.", company.name))
        try:
            bills, errors = self._l10n_md_efactura_fetch_bills(company)
        except EfacturaError as error:
            raise UserError(str(error)) from error
        message = self.env._("New bills: %s", len(bills))
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "warning" if errors else "success",
                "sticky": bool(errors),
                "message": "\n".join([message, *errors]),
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    # ---------------------------------------------------------- scheduled action

    @api.model
    def _cron_l10n_md_efactura(self):
        companies = self.env["res.company"].search([("l10n_md_efactura_enabled", "=", True)])
        for company in companies.filtered(lambda company: company._l10n_md_efactura_is_active()):
            try:
                client = company._l10n_md_efactura_get_client()
            except UserError as error:
                _logger.warning("e-Factura: %s", error)
                continue
            oldest = fields.Date.context_today(self) - timedelta(days=FOLLOW_UP_DAYS)
            followed = self.search(
                [
                    ("company_id", "=", company.id),
                    ("move_type", "=", "out_invoice"),
                    ("l10n_md_efactura_state", "not in", (False, *FINAL_STATES)),
                    "|",
                    ("l10n_md_efactura_state", "=", "to_check"),
                    ("invoice_date", ">=", oldest),
                ],
                order="write_date, id",  # after an interrupted run, continue with the others
            )
            unavailable = False
            for move in followed:
                if not move.try_lock_for_update():
                    continue
                try:
                    move._l10n_md_efactura_update_status(client)
                except EfacturaError as error:
                    _logger.warning("e-Factura: status of %s was not updated: %s", move.name, error)
                    unavailable = error.unavailable
                if not self.env["ir.cron"]._commit_progress(1):
                    return
                if unavailable:
                    break
            if unavailable:
                continue
            try:
                self._l10n_md_efactura_fetch_bills(company)
            except EfacturaError as error:
                _logger.warning("e-Factura: bills of %s were not fetched: %s", company.name, error)
            self.env["ir.cron"]._commit_progress()

# ©  2026 Terrabit
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
"""SOAP client of the Moldovan e-Factura system.

The operations and structures come from the integration guide of the State Tax Service (SFS).
The guide does not print the namespaces, and the WSDL is not publicly readable, so they are
kept together here: this is the only file to change if the service answers differently.
"""

import uuid
from datetime import timedelta

import requests
from lxml import etree

from odoo import fields

DEFAULT_ENDPOINT = "https://efactura-api.sfs.md/Service.svc"

NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
NS_SERVICE = "http://tempuri.org/"
NS_MODEL = "http://schemas.datacontract.org/2004/07/AX.EFactura.Model.ApiModel"
NS_ARRAYS = "http://schemas.microsoft.com/2003/10/Serialization/Arrays"
NS_WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
NS_WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
PASSWORD_TEXT = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText"

ROLE_SUPPLIER = 1
ROLE_BUYER = 2

STATUS_ACCEPTED_FOR_EXECUTION = 1
STATUS_DONE = 2

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60


class EfacturaError(Exception):
    """Failed call.

    `ambiguous`: SFS may have processed the request anyway.
    `unavailable`: the service does not answer, so other calls would fail too.
    """

    def __init__(self, message, ambiguous=False, unavailable=False):
        super().__init__(message)
        self.ambiguous = ambiguous
        self.unavailable = unavailable


def parse_xml(content):
    if isinstance(content, str):
        content = content.encode()
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
    return etree.fromstring(content, parser)


def find(node, name):
    """First descendant with this local name, whatever its namespace."""
    return next(node.iterfind(f".//{{*}}{name}"), None)


def text(node, name):
    child = next(node.iterfind(f"{{*}}{name}"), None)
    return (child.text or "").strip() if child is not None else ""


class EfacturaClient:
    def __init__(self, env, username, password, endpoint=None):
        self.env = env
        self.username = username
        self.password = password
        self.endpoint = endpoint or DEFAULT_ENDPOINT

    # ---------------------------------------------------------------- transport

    def _envelope(self, operation, values):
        now = fields.Datetime.now()  # UTC
        nsmap = {"soap": NS_SOAP, "tns": NS_SERVICE, "ax": NS_MODEL, "wsse": NS_WSSE, "wsu": NS_WSU}
        envelope = etree.Element(f"{{{NS_SOAP}}}Envelope", nsmap=nsmap)
        header = etree.SubElement(envelope, f"{{{NS_SOAP}}}Header")
        security = etree.SubElement(header, f"{{{NS_WSSE}}}Security")
        timestamp = etree.SubElement(security, f"{{{NS_WSU}}}Timestamp")
        for tag, moment in (("Created", now), ("Expires", now + timedelta(minutes=5))):
            etree.SubElement(timestamp, f"{{{NS_WSU}}}{tag}").text = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        token = etree.SubElement(security, f"{{{NS_WSSE}}}UsernameToken")
        etree.SubElement(token, f"{{{NS_WSSE}}}Username").text = self.username
        etree.SubElement(token, f"{{{NS_WSSE}}}Password", Type=PASSWORD_TEXT).text = self.password

        body = etree.SubElement(envelope, f"{{{NS_SOAP}}}Body")
        call = etree.SubElement(body, f"{{{NS_SERVICE}}}{operation}")
        request = etree.SubElement(call, f"{{{NS_SERVICE}}}request")
        self._fill(request, [("RequestId", str(uuid.uuid4())), *values])
        return etree.tostring(envelope, xml_declaration=True, encoding="utf-8")

    def _fill(self, parent, values):
        """`values` is a list, because the service depends on the order of the elements."""
        for name, value in values:
            if value is None or value == "":
                continue
            tag = name if name.startswith("{") else f"{{{NS_MODEL}}}{name}"
            node = etree.SubElement(parent, tag)
            if isinstance(value, list):
                self._fill(node, value)
            else:
                node.text = str(value)

    def _call(self, operation, values, write=False):
        try:
            response = requests.post(
                self.endpoint,
                data=self._envelope(operation, values),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": f'"{NS_SERVICE}IService/{operation}"',
                },
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            )
        except requests.ConnectTimeout as error:
            raise EfacturaError(self.env._("The e-Factura service cannot be reached."), unavailable=True) from error
        except requests.RequestException as error:
            raise EfacturaError(
                self.env._("The e-Factura service did not answer."), ambiguous=write, unavailable=True
            ) from error

        try:
            root = parse_xml(response.content)
        except etree.XMLSyntaxError:
            root = None
        if root is None or etree.QName(root).localname != "Envelope":
            message = self.env._(
                "The e-Factura service answered with HTTP status %s and no valid message.", response.status_code
            )
            refused = 400 <= response.status_code < 500
            raise EfacturaError(message, ambiguous=write and not refused, unavailable=True)

        fault = find(root, "Fault")
        if fault is not None:
            self._raise_fault(fault, write)
        result = find(root, f"{operation}Result")
        if result is None:
            raise EfacturaError(self.env._("The answer of the e-Factura service is not complete."), ambiguous=write)
        return result

    def _raise_fault(self, fault, write):
        details = " ".join(part.strip() for part in fault.itertext() if part.strip())
        if any(word in details for word in ("Security", "Authentication", "Authorization")):
            raise EfacturaError(self.env._("e-Factura refused the API user or its password."))
        message = self.env._("e-Factura reported an error: %s", details[:300])
        raise EfacturaError(message, ambiguous=write)

    def _read(self, operation, values):
        result = self._call(operation, values)
        if text(result, "Status") != str(STATUS_DONE):
            message = text(result, "ErrorMessage") or text(result, "Message")
            raise EfacturaError(self.env._("e-Factura did not execute the request. %s", message))
        return result

    # --------------------------------------------------------------- operations

    def post_invoice(self, invoice_xml):
        """Send one unsigned invoice, as supplier."""
        result = self._call(
            "PostInvoices",
            [("ActorRole", ROLE_SUPPLIER), ("InvoicesXml", invoice_xml), ("InvoicesXmlStatus", "0")],
            write=True,
        )
        status = text(result, "Status")
        if status == str(STATUS_DONE) and text(result, "TotalInvoicesPosted") == "1":
            return
        # "accepted for execution" is not a result yet: the invoice may still be registered
        pending = status == str(STATUS_ACCEPTED_FOR_EXECUTION)
        message = text(result, "ErrorMessage")
        raise EfacturaError(self.env._("e-Factura did not register the invoice. %s", message), ambiguous=pending)

    def search(self, role, status=None, external_id=None, seria=None, number=None, registered=None):
        parameters = [
            ("APIeInvoiceId", external_id),
            ("InvoiceStatus", status),
            ("Number", number),
            (
                "RegisteredOn",
                registered and [("EndDate", f"{registered[1]}T23:59:59Z"), ("StartDate", f"{registered[0]}T00:00:00Z")],
            ),
            ("Seria", seria),
        ]
        result = self._read("SearchInvoices", [("ActorRole", role), ("Parameters", parameters)])
        return [
            {
                "seria": text(node, "Seria"),
                "number": text(node, "Number"),
                "status": text(node, "InvoiceStatus"),
                "message": text(node, "Message"),
            }
            for node in result.iterfind(".//{*}Results/{*}Invoice")
        ]

    def get_invoice_xml(self, seria, number):
        identifier = [("InvoiceIndentificator", [("Number", number), ("Seria", seria)])]  # spelled so by SFS
        result = self._read("GetInvoicesBySeriaNumber", [("SeriaAndNumbers", identifier)])
        node = find(result, "XmlInvoice")
        content = text(node, "XML") or text(node, "Xml") if node is not None else ""
        if not content:
            raise EfacturaError(self.env._("e-Factura did not return the invoice %s.", f"{seria} {number}"))
        return content

    def get_taxpayer(self, idno):
        result = self._read("GetTaxpayersInfo", [("FiscalCodes", [(f"{{{NS_ARRAYS}}}string", idno)])])
        node = find(result, "Taxpayer")
        return {"name": text(node, "Name"), "idno": text(node, "IDNO")} if node is not None else None

Sends customer invoices to the Moldovan e-Factura system of the State Tax Service (SFS), follows
their status and fetches the invoices received from suppliers.

- **Send from Odoo**: the *Send* window of a posted invoice has the option *Send to e-Factura
  (Moldova)*. The invoice arrives in e-Factura as an unsigned draft. It is signed in the SFS portal.
- **Checks before sending**: IDNO, address, bank account and one VAT rate on each line. The message
  names what is missing, and nothing is sent.
- **Status on the invoice**: the fiscal series and number, and the status in e-Factura (signed, sent,
  accepted, rejected, cancelled), updated by a scheduled action or by a button.
- **No duplicates after a lost answer**: when the service does not answer, the invoice is marked *To
  be checked*. Odoo sends it again only after it searched for it in e-Factura and did not find it.
- **Vendor bills**: the invoices received in e-Factura become draft bills, with the lines, the VAT and
  the original XML. A supplier that is not in Odoo is created from the invoice.

**Beta.** The module follows the integration guide published by SFS and is tested with simulated
answers. It was not used yet with the real service. Test it with your API user before you rely on it.

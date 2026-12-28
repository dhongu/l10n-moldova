**Step 1 — Send the invoice.** Post the invoice and click *Send*. Select *Send to e-Factura
(Moldova)*. The status becomes *Draft in e-Factura*.

**Step 2 — Sign the invoice.** Sign it in the SFS portal. Odoo does not sign invoices.

**Step 3 — Follow the status.** The tab *e-Factura Moldova* shows the status, the fiscal series and
number, and the XML. A scheduled action updates them every 4 hours. To update them now, click *Update
Status*.

**Step 4 — Fetch the vendor bills.** Go to *Accounting > Vendors > Fetch from e-Factura (Moldova)*. The
scheduled action also fetches them. Check each draft bill before you post it.

### Special cases

- **To be checked**: the service did not answer, and the invoice may be registered. Click *Update
  Status*, or send the invoice again: Odoo searches for it first.
- **Rejected by buyer**: the reason is in the chatter. You can reset the invoice to draft, correct it
  and send it again.
- **Draft deleted in the portal**: an accounting administrator clicks *Reset e-Factura Status*. Check in
  the portal first that the invoice is not there.
- An invoice that is active in e-Factura cannot be reset to draft. Cancel it in the portal first.

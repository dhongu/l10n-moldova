Send customer invoices to e-Factura, follow their status, and get the invoices of your suppliers as draft
bills. An authorised person signs the invoices in the SFS portal. Odoo does not sign invoices.

In Odoo Community, the *Accounting* application has the name *Invoicing*.

**Step 1 — Send the invoice**

1. Open a posted customer invoice and click *Send*.
2. Make sure that *Send to e-Factura (Moldova)* is selected.
3. Click *Generate*. If you also send the invoice by email, the button is *Send*.

![Send window of a posted invoice, with the option Send to e-Factura (Moldova) selected](static/description/en/03_trimitere_factura.png)

Odoo examines the data first. If the data is complete, the status becomes *Draft in e-Factura*. The tab
*e-Factura Moldova* shows the status and the XML.

![Tab e-Factura Moldova of an invoice with the status Draft in e-Factura](static/description/en/04_ciorna_in_efactura.png)

**Step 2 — Sign the invoice**

Sign the invoice in the SFS portal.

**Step 3 — Follow the status**

Open the tab *e-Factura Moldova* and click *Update Status*. Odoo shows the status, the fiscal series and the
fiscal number. A scheduled action also updates them every 4 hours.

![Tab e-Factura Moldova with the status Sent to buyer, the fiscal series and the fiscal number](static/description/en/05_stare_serie_numar.png)

**Step 4 — Fetch the vendor bills**

Open *Accounting > Vendors > Fetch from e-Factura (Moldova)*. The scheduled action also fetches the bills.

![Vendors menu with the item Fetch from e-Factura (Moldova)](static/description/en/06_meniu_preluare.png)

Odoo shows the number of new bills and adds them to the list as drafts. The list shows the amounts of vendor
bills with a minus sign.

![List of vendor bills with a new draft bill and the message New bills: 1](static/description/en/07_facturi_preluate.png)

**Step 5 — Examine and post the bill**

1. Compare the vendor, the date, the lines, the VAT and the total with the original invoice.
2. Examine the account of each line. Odoo uses the default account.
3. Click *Confirm*.

![Draft vendor bill created from e-Factura, with two lines and their VAT](static/description/en/08_factura_furnizor_ciorna.png)

The tab *e-Factura Moldova* of the bill keeps the original XML.

![Tab e-Factura Moldova of the vendor bill, with the series, the number and the original XML](static/description/en/09_factura_furnizor_efactura.png)

The tab *Journal Items* shows the accounts of the draft bill.

![Tab Journal Items of the draft vendor bill](static/description/en/10_factura_furnizor_nota.png)

**Special cases**

**Data is missing.** Odoo names what is missing and sends nothing. Correct the data and send the invoice again.

![Message with the missing Tax ID and address of a customer](static/description/en/11_date_lipsa.png)

**To be checked.** The service did not answer, and the invoice can be registered. Click *Update Status*, or
send the invoice again: Odoo searches for it first.

![Invoice with the status To be checked](static/description/en/12_de_verificat.png)

**Rejected by buyer.** The reason is in the chatter. Reset the invoice to draft, correct it and send it again.

![Rejected invoice with the reason in the chatter](static/description/en/13_refuzata_de_cumparator.png)

**Draft deleted in the portal.** Make sure in the portal that the invoice is not there. If it is there, a new
sending creates a duplicate. Then an accounting administrator clicks *Reset e-Factura Status*.

**Active invoice with an error.** You cannot reset an active invoice to draft. Cancel it in the portal, then
click *Update Status*.

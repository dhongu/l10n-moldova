1. In the SFS portal, a user with the *Manager* role creates the API user: *Setări > Utilizatorii
   companiei > Creează un utilizator API*.
2. In Odoo, fill in the IDNO of the company in *Tax ID*, then its street, city and bank account.
3. Go to *Accounting > Configuration > Settings*, section *e-Factura Moldova*. The section is visible
   for a company in Moldova.
4. Select *Use e-Factura (Moldova)*. Fill in the API user and the password. Save.
5. Click *Test Connection*. Odoo shows the name of the company from the taxpayer register.

The currency of the company must be MDL. For a partner registered for VAT, fill in *VAT Code
(Moldova)* on the *Accounting* tab. In Odoo Community, the tab is *Invoicing*. This code is not the IDNO.
The field is visible for a company in Moldova. In Odoo 20, a partner is a company when its *Tax ID* is filled in.

An invoice in another currency is sent in MDL, at the rate of the invoice. In Odoo 20, a currency rate applies from
the day after its date. For the invoices of 10 December, enter the rate with the date 9 December.

![Settings, section e-Factura Moldova, with the API user, the password and the result of the connection test](static/description/en/01_configurare_conexiune.png)

![Partner with the IDNO in the Tax ID field and the VAT Code (Moldova) on the Accounting tab](static/description/en/02_partener_cod_tva.png)

## 20.0.1.0.1 (2026-12-31)

**Changed**

- Migration to Odoo 20.0. The Tax ID is validated by Odoo itself, because the module `base_vat` does not exist
  anymore. The IDNO is still validated by this module before sending.
- The bank name and the BIC sent to e-Factura come from the bank account, because Odoo 20 has no separate banks.
- User guide, consultant sheet, screenshots and demo GIF made on Odoo 20.0.

## 19.0.1.0.1 (2026-12-31)

**Added**

- Consultant sheet in Romanian (readme/FISA_CONSULTANT.md).
- Screenshots in Romanian and English, and a demo GIF. The user guide shows the English screenshots.

## 19.0.1.0.0 (2026-12-28)

**Added**

- Customer invoices sent to e-Factura as unsigned drafts, with checks before sending.
- Status, fiscal series and number, updated by a scheduled action or a button.
- Vendor bills fetched from e-Factura as draft bills.

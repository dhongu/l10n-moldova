- **Signature in the portal.** SFS describes a semi-automated integration: the accounting system sends
  unsigned invoices, and an authorised person signs them in the portal. Odoo keeps no certificates.
- **A write is never repeated automatically.** A lost answer can hide a registered invoice. The invoice is
  marked before the call and searched by its own identifier before a new attempt.
- **The search tries every status.** The guide does not say what a search without a status returns.
- **No dependency on the chart of accounts.** The module works with any chart, for a company in Moldova.
- **Not confirmed.** The service address, the XML namespaces, and the attributes of the parties beyond
  the IDNO and the bank account are not in the public guide. They are kept in `efactura_client.py` and in
  `_l10n_md_efactura_build_xml`.

-- a copy of the database must not send invoices to e-Factura
UPDATE res_company
   SET l10n_md_efactura_enabled = false,
       l10n_md_efactura_username = NULL,
       l10n_md_efactura_password = NULL;

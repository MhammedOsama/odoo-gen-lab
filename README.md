# Gen Lab: Odoo 19 ERP customisation

![Odoo](https://img.shields.io/badge/Odoo-19.0-714B67) ![Python](https://img.shields.io/badge/Python-3-3776AB)

ERP implementation for a medical lab supplies distributor: hospital supply contracts, bank letters of guarantee, lot/expiry-aware inventory, and an approval-driven accounting flow.

Built by **Mohamed Osama** together with **Ezzeldin Mohamed**.

## Custom modules

| Module | What it does |
|---|---|
| `contract_management` | Supply contracts per customer/hospital and branch with contract lines, remaining quantities, product replacement (old lot to new lot) with automatic price differences, sale/purchase logistics lines, journal entries and a PDF contract report. |
| `bank_guarantee` | Bank letters of guarantee linked to contracts: coverage %, amount in words, extensions (parent/child guarantees), confirmation and reversal journal entries, configurable accounts. |
| `account_management` | Merged invoices, invoice deduction wizard with tax handling, cheque-book (pitch) tracking, multi-stage review workflow (upload, inspection, review, payment, cashing) with attachments, sales and accountant approvals. |
| `stock_product_edits` | Approval flow on receipts, automatic credit notes and journal entries from pickings, manual lot/expiry entry, analytic distribution on stock moves. |

## Required external modules

The live project also used **Post Dated Cheque Management** by Softhealer Technologies (`sh_pdc`, `sh_pdc_ent`). It is a paid OPL-1 module, so it is not included here; get it from the Odoo Apps store if you need it.

## Installation

1. Add this repository to your Odoo 19.0 `addons_path`.
2. Update the apps list and install the modules above.

## Licence

Custom modules follow the licence declared in each `__manifest__.py`.

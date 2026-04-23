from odoo import models, fields, api, _, Command
from odoo.exceptions import ValidationError


class InvoiceDeductionWizard(models.TransientModel):
    _name = 'invoice.deduction.wizard'
    _description = 'Invoice Deduction Wizard'

    deduction_tax_id = fields.Many2one(
        'account.tax',
        string='استقطاع',
        required=True,
        domain="[('name', 'ilike', 'WH'), ('type_tax_use', '=', tax_use)]",
    )

    tax_use = fields.Selection(
        [('sale', 'Sales'), ('purchase', 'Purchases')],
        compute='_compute_tax_use'
    )

    @api.depends_context('active_ids')
    def _compute_tax_use(self):
        invoices = self.env['account.move'].browse(self.env.context.get('active_ids', []))
        for wizard in self:
            if invoices and all(inv.move_type in ('in_invoice', 'in_refund') for inv in invoices):
                wizard.tax_use = 'purchase'
            else:
                wizard.tax_use = 'sale'

    def action_apply(self):
        self.ensure_one()

        invoices = self.env['account.move'].browse(self.env.context.get('active_ids', []))
        if not invoices:
            raise ValidationError(_("No invoices selected."))

        for inv in invoices:
            if inv.move_type not in ('out_invoice', 'out_refund', 'in_invoice', 'in_refund'):
                continue

            expected_tax_use = 'sale' if inv.move_type in ('out_invoice', 'out_refund') else 'purchase'

            if self.deduction_tax_id.type_tax_use not in (expected_tax_use, 'none'):
                raise ValidationError(_("Selected deduction tax is not valid for this invoice type."))

            wh_taxes = self.env['account.tax'].search([
                ('name', 'ilike', 'WH'),
                ('type_tax_use', 'in', [expected_tax_use, 'none']),
            ])

            was_posted = inv.state == 'posted'
            if was_posted:
                inv.button_draft()

            target_lines = inv.invoice_line_ids.filtered(
                lambda l: l.display_type == 'product'
            )

            if not target_lines:
                raise ValidationError(_("No product invoice lines found to apply deduction on."))

            commands = []
            for line in target_lines:
                other_taxes = line.tax_ids.filtered(lambda t: t.id not in wh_taxes.ids)
                new_taxes = other_taxes | self.deduction_tax_id

                commands.append(Command.update(line.id, {
                    'tax_ids': [(6, 0, new_taxes.ids)],
                }))

            inv.with_context(check_move_validity=False).write({
                'invoice_line_ids': commands,
            })

            inv.invalidate_recordset(['invoice_line_ids', 'line_ids'])

            if was_posted:
                inv.action_post()

        return {'type': 'ir.actions.client', 'tag': 'reload'}
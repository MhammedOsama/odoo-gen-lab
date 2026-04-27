from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

class MergedInvoice(models.Model):
    _name = 'merged.invoice'
    _description = 'Collected Invoice'
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    partner_id = fields.Many2one('res.partner', required=True)
    invoice_date = fields.Date(default=fields.Date.today)
    currency_id = fields.Many2one('res.currency')
    state = fields.Selection([('draft','Draft'),('posted','Posted'),('cancel','Cancelled'),], default='draft')
    line_ids = fields.One2many('merged.invoice.line', 'merged_invoice_id')
    collected_invoice_ids = fields.Many2many('account.move')
    amount_total = fields.Monetary(compute="_compute_total")

    def action_post(self):
        for rec in self:
            rec.state = 'posted'

    def action_cancel(self):
        for rec in self:
            rec.state = 'cancel'

    def action_reset_to_draft(self):
        for rec in self:
            rec.state = 'draft'

    @api.model
    def create(self, vals):
        for v in vals:
            if v.get('name', 'New') == 'New':
                v['name'] = self.env['ir.sequence'].next_by_code('merged.invoice')
        return super().create(vals)

    @api.depends('line_ids.price_subtotal_with_tax')
    def _compute_total(self):
        for rec in self:
            rec.amount_total = sum(l.price_subtotal_with_tax for l in rec.line_ids)

class MergedInvoiceLine(models.Model):
    _name = 'merged.invoice.line'

    merged_invoice_id = fields.Many2one('merged.invoice')
    product_id = fields.Many2one('product.product')
    name = fields.Char()
    quantity = fields.Float()
    price_unit = fields.Float()
    account_id = fields.Many2one('account.account')
    tax_ids = fields.Many2many('account.tax')
    price_subtotal_without_tax = fields.Float(compute='_compute_price_subtotal')
    price_subtotal_with_tax = fields.Float(compute='_compute_price_subtotal')

    @api.depends('quantity', 'price_unit', 'tax_ids')
    def _compute_price_subtotal(self):
        for rec in self:
            taxes = rec.tax_ids.compute_all(
                rec.price_unit,
                currency=rec.merged_invoice_id.currency_id,
                quantity=rec.quantity,
                product=rec.product_id,
                partner=rec.merged_invoice_id.partner_id,
            )

            rec.price_subtotal_without_tax = taxes['total_excluded']
            rec.price_subtotal_with_tax = taxes['total_included']



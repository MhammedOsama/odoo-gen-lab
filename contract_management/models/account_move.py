from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    contract_ids = fields.Many2many(
        'contract.management',
        'account_move_contract_rel',
        'move_id',
        'contract_id',
        string="Contracts"
    )

    contract_no = fields.Char(
        string="Contract No",
        compute="_compute_contract_no"
    )

    available_product_ids = fields.Many2many(
        'product.product',
        compute='_compute_available_product_ids',
        string="Available Products"
    )

    @api.depends('contract_ids')
    def _compute_contract_no(self):
        for rec in self:
            rec.contract_no = ', '.join(
                [c for c in rec.contract_ids.mapped('contract_no') if c]
            )

    @api.depends('contract_ids', 'contract_ids.line_ids.product_id')
    def _compute_available_product_ids(self):
        for rec in self:
            if rec.move_type in ('out_invoice', 'out_refund') and rec.contract_ids:
                rec.available_product_ids = rec.contract_ids.mapped('line_ids.product_id')
            else:
                rec.available_product_ids = self.env['product.product']

    @api.onchange('contract_ids')
    def _onchange_contract_ids(self):
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund'):
                continue

            allowed_products = move.contract_ids.mapped('line_ids.product_id') if move.contract_ids else self.env['product.product']

            for line in move.invoice_line_ids.filtered(
                lambda l: not l.display_type and l.product_id and l.product_id not in allowed_products
            ):
                line.product_id = False

    def action_post(self):
        for rec in self:
            if rec.move_type in ('out_invoice', 'out_refund') and rec.contract_ids:
                allowed_products = rec.contract_ids.mapped('line_ids.product_id')
                for line in rec.invoice_line_ids.filtered(lambda l: not l.display_type):
                    if line.product_id and line.product_id not in allowed_products:
                        raise ValidationError(_(
                            "Product '%s' is not included in the selected contracts."
                        ) % line.product_id.display_name)

        return super().action_post()


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    available_product_ids = fields.Many2many(
        'product.product',
        related='move_id.available_product_ids',
        string="Available Products",
    )

    product_id = fields.Many2one(
        'product.product',
        string='Product',
        domain="[('id', 'in', available_product_ids)]",
        check_company=True,
    )

    @api.onchange('product_id')
    def _onchange_product_id_contract_domain(self):
        for line in self:
            if (
                line.move_id.move_type in ('out_invoice', 'out_refund')
                and line.move_id.contract_ids
                and line.product_id
                and line.product_id not in line.available_product_ids
            ):
                line.product_id = False
                return {
                    'warning': {
                        'title': _('Invalid Product'),
                        'message': _('This product is not included in the selected contract.'),
                    }
                }
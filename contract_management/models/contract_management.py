from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import date, timedelta


class ContractManagement(models.Model):
    _name = "contract.management"
    _description = "Contract Management"
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(default="New", copy=False)
    contract_no = fields.Char(string="Contract No", copy=False)

    contract_type = fields.Selection([
        ('vendor', 'Vendor'),
        ('customer', 'Customer')
    ], required=True)

    partner_id = fields.Many2one('res.partner', required=True)

    contract_expiry_date = fields.Date(required=True)
    before_expiry_in_days = fields.Integer(default=7)

    expiry_state = fields.Selection([
        ('draft', 'Draft'),
        ('running', 'Running'),
        ('expiring', 'Expiring Soon'),
        ('expired', 'Expired')
    ],default='draft')
    is_draft = fields.Boolean(default=True)

    line_ids = fields.One2many(
        'contract.management.line',
        'contract_id'
    )

    sale_count = fields.Integer(compute="_compute_counts")
    purchase_count = fields.Integer(compute="_compute_counts")

    def action_run(self):
        for rec in self:
            rec.is_draft = False
            rec._compute_expiry_state()

    def _compute_counts(self):
        for rec in self:
            rec.sale_count = self.env['sale.order'].search_count([
                ('contract_id', '=', rec.id)
            ])
            rec.purchase_count = self.env['purchase.order'].search_count([
                ('contract_id', '=', rec.id)
            ])

    def action_view_sales(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Sales',
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('contract_id', '=', self.id)]
        }

    def action_view_purchases(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Purchases',
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('contract_id', '=', self.id)]
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('contract.management')
        return super().create(vals_list)

    # =========================
    # Expiry Logic
    # =========================
    def _compute_expiry_state(self):
        today = fields.Date.today()
        for rec in self:
            if not rec.is_draft:
                if not rec.contract_expiry_date:
                    rec.expiry_state = 'running'
                    continue

                if today > rec.contract_expiry_date:
                    rec.expiry_state = 'expired'
                elif (rec.contract_expiry_date - today).days <= rec.before_expiry_in_days:
                    rec.expiry_state = 'expiring'
                else:
                    rec.expiry_state = 'running'

    def _cron_check_expiry(self):
        contracts = self.search([])
        contracts._compute_expiry_state()

class ContractManagementLine(models.Model):
    _name = "contract.management.line"
    _description = "Contract Products"

    contract_id = fields.Many2one(
        'contract.management',
        required=True,
        ondelete='cascade'
    )

    product_id = fields.Many2one(
        'product.product',
        required=True
    )

    quantity = fields.Float(required=True)

    consumed_quantity = fields.Float(
        compute="_compute_consumed_quantity",
        store=True
    )

    remaining_quantity = fields.Float(
        compute="_compute_remaining_quantity",
        store=True
    )

    # =========================
    # كمية مستخدمة
    # =========================
    @api.depends('contract_id', 'product_id')
    def _compute_consumed_quantity(self):
        for rec in self:
            consumed = 0.0
            contract = rec.contract_id

            if contract.contract_type == 'vendor':
                lines = self.env['purchase.order.line'].search([
                    ('order_id.contract_id', '=', contract.id),
                    ('product_id', '=', rec.product_id.id),
                    ('order_id.state', 'in', ['purchase', 'done']),
                ])
                consumed = sum(lines.mapped('product_uom_qty'))

            elif contract.contract_type == 'customer':
                lines = self.env['sale.order.line'].search([
                    ('order_id.contract_id', '=', contract.id),
                    ('product_id', '=', rec.product_id.id),
                    ('order_id.state', 'in', ['sale', 'done']),
                ])
                consumed = sum(lines.mapped('product_uom_qty'))

            rec.consumed_quantity = consumed

    @api.depends('quantity', 'consumed_quantity')
    def _compute_remaining_quantity(self):
        for rec in self:
            rec.remaining_quantity = rec.quantity - rec.consumed_quantity

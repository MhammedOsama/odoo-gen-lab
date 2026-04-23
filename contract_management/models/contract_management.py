from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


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
    ], default='draft', compute="_compute_expiry_state", store=True)

    line_ids = fields.One2many('contract.management.line', 'contract_id')

    sale_count = fields.Integer(compute="_compute_counts")
    purchase_count = fields.Integer(compute="_compute_counts")

    is_locked = fields.Boolean(compute="_compute_is_locked")

    analytic_account_id = fields.Many2one(
    'account.analytic.account',
    string='Analytic Account',
    copy=False,
    )
    analytic_distribution = fields.Json(
        string='Analytic Distribution',
        copy=False,
    )
    analytic_precision = fields.Integer(
        string='Analytic Precision',
        default=2,
    )


    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
            for move in self:
                if move.analytic_account_id:
                    move.analytic_distribution = {
                        str(move.analytic_account_id.id): 100.0
                    }
                else:
                    move.analytic_distribution = False

    @api.onchange('analytic_distribution')
    def _onchange_analytic_distribution(self):
        for move in self:
            distribution = move.analytic_distribution or {}
            if distribution and len(distribution) == 1:
                move.analytic_account_id = int(list(distribution.keys())[0])
            else:
                move.analytic_account_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('picking_id') and not vals.get('analytic_distribution'):
                picking = self.env['stock.picking'].browse(vals['picking_id'])
                if picking.analytic_account_id:
                    vals['analytic_account_id'] = picking.analytic_account_id.id
                    vals['analytic_distribution'] = {
                        str(picking.analytic_account_id.id): 100.0
                    }
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)

        for move in self:
            if 'analytic_account_id' in vals:
                if move.analytic_account_id:
                    super(ContractManagement, move).write({
                        'analytic_distribution': {
                            str(move.analytic_account_id.id): 100.0
                        }
                    })
                else:
                    super(ContractManagement, move).write({
                        'analytic_distribution': False
                    })

            elif 'analytic_distribution' in vals:
                distribution = move.analytic_distribution or {}
                if distribution and len(distribution) == 1:
                    analytic_id = int(list(distribution.keys())[0])
                    if move.analytic_account_id.id != analytic_id:
                        super(ContractManagement, move).write({
                            'analytic_account_id': analytic_id
                        })
                else:
                    if move.analytic_account_id:
                        super(ContractManagement, move).write({
                            'analytic_account_id': False
                        })

        return res








    def _compute_is_locked(self):
        for rec in self:
            rec.is_locked = (
                rec.expiry_state == 'running'
                and not self.env.user.can_edit_contract_after_run
            )

    def _user_can_edit_after_run(self):
        return bool(self.env.user.can_edit_contract_after_run)

    def unlink(self):
        for rec in self:
            if rec.expiry_state != 'draft':
                raise ValidationError(_("You can only delete contracts in Draft state."))
        return super().unlink()

    def write(self, vals):
        allowed_when_locked = {'expiry_state'}

        for rec in self:
            if rec.expiry_state == 'running' and not rec._user_can_edit_after_run():
                if set(vals.keys()) - allowed_when_locked:
                    raise ValidationError(
                        _("This contract is readonly while it is Running. Only authorized users can edit it.")
                    )
        return super().write(vals)

    def action_run(self):
        for rec in self:
            rec.expiry_state = 'running'

    def _compute_counts(self):
        for rec in self:
            rec.sale_count = self.env['sale.order'].search_count([
                ('contract_ids', 'in', rec.id)
            ])
            rec.purchase_count = self.env['purchase.order'].search_count([
                ('contract_ids', 'in', rec.id)
            ])

    def action_view_sales(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Sales',
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('contract_ids', 'in', self.id)]
        }

    def action_view_purchases(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Purchases',
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('contract_ids', 'in', self.id)]
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('contract.management')
        return super().create(vals_list)

    @api.depends('contract_expiry_date', 'before_expiry_in_days', 'expiry_state')
    def _compute_expiry_state(self):
        today = fields.Date.today()
        for rec in self:
            if rec.expiry_state == 'draft':
                continue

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

    product_id = fields.Many2one('product.product', required=True)
    quantity = fields.Float(required=True, default=1.0)

    unit_price = fields.Float(string="Unit Price", default=0.0)
    discount = fields.Float(string="Discount %", default=0.0)
    bonus_qty = fields.Float(string="Bonus Qty", default=0.0)

    total_qty = fields.Float(string="Total Qty", compute="_compute_total_qty", store=True)
    subtotal = fields.Float(string="Subtotal", compute="_compute_subtotal", store=True)

    consumed_quantity = fields.Float(compute="_compute_consumed_quantity", store=True)
    remaining_quantity = fields.Float(compute="_compute_remaining_quantity", store=True)

    def _user_can_edit_after_run(self):
        return bool(self.env.user.can_edit_contract_after_run)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            contract = self.env['contract.management'].browse(vals.get('contract_id'))
            if contract and contract.expiry_state == 'running' and not self._user_can_edit_after_run():
                raise ValidationError(
                    _("You can't add lines while the contract is Running unless you have permission.")
                )
        return super().create(vals_list)

    def write(self, vals):
        for rec in self:
            if rec.contract_id.expiry_state == 'running' and not self._user_can_edit_after_run():
                raise ValidationError(
                    _("You can't modify contract lines while the contract is Running unless you have permission.")
                )
        return super().write(vals)

    def unlink(self):
        for rec in self:
            if rec.contract_id.expiry_state == 'running' and not self._user_can_edit_after_run():
                raise ValidationError(
                    _("You can't delete contract lines while the contract is Running unless you have permission.")
                )
        return super().unlink()

    @api.depends('quantity', 'bonus_qty')
    def _compute_total_qty(self):
        for rec in self:
            rec.total_qty = (rec.quantity or 0.0) + (rec.bonus_qty or 0.0)

    @api.depends('quantity', 'unit_price', 'discount')
    def _compute_subtotal(self):
        for rec in self:
            qty = rec.quantity or 0.0
            price = rec.unit_price or 0.0
            disc = rec.discount or 0.0
            disc = max(0.0, min(100.0, disc))
            rec.subtotal = qty * price * (1 - (disc / 100.0))

    @api.depends('contract_id', 'product_id')
    def _compute_consumed_quantity(self):
        for rec in self:
            consumed = 0.0
            contract = rec.contract_id

            if contract.contract_type == 'vendor':
                lines = self.env['purchase.order.line'].search([
                    ('order_id.contract_ids', 'in', contract.id),
                    ('product_id', '=', rec.product_id.id),
                    ('order_id.state', 'in', ['purchase', 'done']),
                ])
                consumed = sum(lines.mapped('product_uom_qty'))

            elif contract.contract_type == 'customer':
                lines = self.env['sale.order.line'].search([
                    ('order_id.contract_ids', 'in', contract.id),
                    ('product_id', '=', rec.product_id.id),
                    ('order_id.state', 'in', ['sale', 'done']),
                ])
                consumed = sum(lines.mapped('product_uom_qty'))

            rec.consumed_quantity = consumed

    @api.depends('quantity', 'consumed_quantity')
    def _compute_remaining_quantity(self):
        for rec in self:
            rec.remaining_quantity = (rec.quantity or 0.0) - (rec.consumed_quantity or 0.0)
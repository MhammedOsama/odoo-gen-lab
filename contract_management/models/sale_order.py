from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    contract_id = fields.Many2one('contract.management', string="Contract")
    contract_no = fields.Char(string="Contract No")
    logistics_line_ids = fields.One2many('sale.logistics.line', 'order_id', string="Logistics")
    available_product_ids = fields.Many2many('product.product', compute='_compute_available_product_ids')
    branch_id = fields.Many2one('res.partner', domain="[('parent_id','=', partner_id), ('is_company','=', False)]")
    hospital_id = fields.Many2one('res.partner')
    branch_ref = fields.Char(compute="_compute_branch_ref", inverse="_inverse_branch_ref", store=True)
    replacement_ids = fields.One2many('product.replacement', 'sale_order_id')
    replacement_count = fields.Integer(compute='_compute_replacement_count')

    def _compute_replacement_count(self):
        for rec in self:
            rec.replacement_count = len(rec.replacement_ids)

    @api.onchange('partner_id')
    def _onchange_partner_id_clear_branch(self):
        self.branch_id = False
        self.branch_ref = False

    def _inverse_branch_ref(self):
        pass

    @api.depends("hospital_id")
    def _compute_branch_ref(self):
        for rec in self:
            if rec.hospital_id:
                rec.branch_ref = rec.hospital_id.ref or ""
            else:
                rec.branch_ref = False

    @api.depends('contract_id')
    def _compute_available_product_ids(self):
        for rec in self:
            rec.available_product_ids = rec.contract_id.line_ids.mapped('product_id')

    @api.onchange('contract_id')
    @api.constrains('contract_id')
    def _onchange_contract_id(self):
        if self.contract_id:
            logistics_lines = []
            self.update({
                'contract_no': self.contract_id.contract_no,
            })

            for contract_line in self.contract_id.line_ids:
                logistics_lines.append((0, 0, {
                    'product_id': contract_line.product_id.id,
                    'remaining_qty': contract_line.remaining_quantity,
                }))

            self.logistics_line_ids = [(5, 0, 0)] + logistics_lines
        else:
            self.logistics_line_ids = [(5, 0, 0)]

    def _create_immediate_payment_activity(self):
        activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        immediate_term = self.env['account.payment.term'].search([
            ('name', '=', 'Immediate Payment')
        ], limit=1)
        notify_user = self.env['res.users'].search([
            ('login', '=', 'test.accountant')
        ], limit=1)

        if not activity_type or not immediate_term or not notify_user:
            return

        sale_order_model_id = self.env['ir.model']._get_id('sale.order')

        for order in self:
            if not order.payment_term_id or order.payment_term_id.id != immediate_term.id:
                continue

            existing_activity = self.env['mail.activity'].search([
                ('res_model_id', '=', sale_order_model_id),
                ('res_id', '=', order.id),
                ('user_id', '=', notify_user.id),
                ('summary', '=', 'Immediate Payment Order'),
            ], limit=1)

            if existing_activity:
                continue

            self.env['mail.activity'].create({
                'activity_type_id': activity_type.id,
                'res_model_id': sale_order_model_id,
                'res_id': order.id,
                'user_id': notify_user.id,
                'summary': 'Immediate Payment Order',
                'note': _(
                    'Sales Order %s was confirmed with Immediate Payment. Please review it.'
                ) % order.name,
                'date_deadline': fields.Date.today(),
            })

    def action_confirm(self):
        for order in self:
            if not order.payment_term_id:
                raise ValidationError(_("Please set Payment Terms before confirming the sales order."))

            if not order.contract_id:
                contract = self.env['contract.management'].search([
                    ('contract_type', '=', 'customer'),
                    ('partner_id', '=', order.partner_id.id),
                    ('expiry_state', '!=', 'expired'),
                ], limit=1)
                if contract:
                    order.contract_id = contract

            if order.contract_id and order.contract_id.expiry_state == 'expired':
                raise ValidationError(_("Contract is expired."))

            if order.contract_id:
                for line in order.order_line:
                    line._check_contract_quantity()

            order.order_line.write({
                'posted_on': fields.Datetime.now()
            })

        res = super().action_confirm()

        self.picking_ids.write({
            'state': 'draft'
        })

        for order in self:
            if order.contract_id:
                order.contract_id.line_ids._compute_consumed_quantity()

        self._create_immediate_payment_activity()

        return res

    def action_create_replacement(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'New Replacement',
            'res_model': 'product.replacement',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_sale_order_id': self.id,
            }
        }

    def action_open_replacements(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Replacements',
            'res_model': 'product.replacement',
            'view_mode': 'list,form',
            'domain': [('sale_order_id', '=', self.id)],
            'context': {
                'default_sale_order_id': self.id,
            }
        }


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    product_image = fields.Binary(string="Product Image", attachment=True)
    product_image_filename = fields.Char(string="Image Filename")

    contract_remaining_qty = fields.Float(
        string="Remaining Qty",
        compute="_compute_contract_remaining_qty"
    )
    last_sale_price = fields.Float(
        string="Last Sale Price",
        compute='_compute_last_sale_price'
    )
    posted_on = fields.Datetime(string="Posted On")
    bonus_qty = fields.Float(string="Bonus Qty", default=0.0)
    total_qty = fields.Float(string="Total Qty", compute="_compute_total_qty", store=True)
    contract_id = fields.Many2one('contract.management', string="Contract")
    cost_price = fields.Float(string="Cost Price", compute="_compute_cost_price", store=True)
    has_skip_prices_validation = fields.Boolean(compute='_compute_has_skip_prices_validation')

    def _compute_has_skip_prices_validation(self):
        for rec in self:
            rec.has_skip_prices_validation = self.env.user.has_group('contract_management.skip_prices_validation')

    @api.depends('product_id')
    def _compute_cost_price(self):
        for line in self:
            line.cost_price = line.product_id.standard_price if line.product_id else 0

    @api.depends('product_uom_qty', 'bonus_qty')
    def _compute_total_qty(self):
        for rec in self:
            rec.total_qty = (rec.product_uom_qty or 0.0) + (rec.bonus_qty or 0.0)

    @api.constrains('cost_price', 'price_unit')
    def _check_prices(self):
        for rec in self:
            if not rec.has_skip_prices_validation and rec.cost_price > rec.price_unit:
                raise ValidationError(_(
                    "You cannot save this order because the Unit Price is lower than the Cost Price. "
                    "Please contact your manager to request approval."
                ))

    @api.depends('product_id')
    def _compute_last_sale_price(self):
        for rec in self:
            if not rec.product_id:
                rec.last_sale_price = 0
                continue

            last_line = self.search([
                ('product_id', '=', rec.product_id.id),
                ('order_id.state', '=', 'sale'),
                ('id', '!=', rec.id),
                ('posted_on', '!=', False),
            ], order='posted_on desc, id desc', limit=1)

            rec.last_sale_price = last_line.price_unit if last_line else 0.0

    def _check_contract_quantity(self):
        for line in self:
            if not line.order_id.contract_id:
                continue

            contract_line = self.env['contract.management.line'].search([
                ('product_id', '=', line.product_id.id),
                ('contract_id', '=', line.order_id.contract_id.id),
            ], limit=1)

            if not contract_line:
                raise ValidationError(
                    _("Product '%s' is not listed in the contract. Please use only contracted products.")
                    % line.product_id.name
                )

            if line.total_qty > contract_line.remaining_quantity and contract_line.quantity:
                raise ValidationError(
                    _("You exceeded the contract quantity for product '%s'. Remaining: %s")
                    % (line.product_id.name, contract_line.remaining_quantity)
                )

    def _compute_contract_remaining_qty(self):
        for line in self:
            contract = line.order_id.contract_id
            if not contract:
                line.contract_remaining_qty = 0.0
                continue

            contract_line = self.env['contract.management.line'].search([
                ('contract_id', '=', contract.id),
                ('product_id', '=', line.product_id.id),
            ], limit=1)

            line.contract_remaining_qty = contract_line.remaining_quantity if contract_line else 0.0

    def _prepare_invoice_line(self, **optional_values):
        vals = super()._prepare_invoice_line(**optional_values)
        vals.update({
            'product_image': self.product_image,
            'product_image_filename': self.product_image_filename,
        })
        return vals


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    product_image = fields.Binary(string="Product Image", attachment=True)
    product_image_filename = fields.Char(string="Image Filename")


class SaleLogisticsLine(models.Model):
    _name = "sale.logistics.line"
    _description = "Sale Logistics Line"

    order_id = fields.Many2one('sale.order', ondelete='cascade')
    product_id = fields.Many2one('product.product', string="Product")
    remaining_qty = fields.Float(string="Remaining Qty")
    length = fields.Float(string="Length")
    width = fields.Float(string="Width")
    height = fields.Float(string="Height")
    volume = fields.Float(string="Volume", compute='_compute_volume', store=True)

    @api.depends('length', 'width', 'height')
    def _compute_volume(self):
        for rec in self:
            rec.volume = rec.length * rec.height * rec.width
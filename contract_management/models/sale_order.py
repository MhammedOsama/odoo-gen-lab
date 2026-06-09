from typing import Sequence

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import math

from odoo.orm.types import ValuesType



CONTAINER_VOLUMES = {
    '20ft': 33.0,
    '40ft': 67.0,
    '40hc': 76.0,
}

CONTAINER_MAX_WEIGHT = {
    '20ft': 28000,
    '40ft': 28000,
    '40hc': 26500,
}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )

    contract_ids = fields.Many2many(
        'contract.management',
        'sale_order_contract_rel',
        'order_id',
        'contract_id',
        string="Contracts"
    )
    contract_no = fields.Char(string="Contract No", compute="_compute_contract_no")
    logistics_line_ids = fields.One2many('sale.logistics.line', 'order_id', string="Logistics")
    available_product_ids = fields.Many2many(
        'product.product',
        compute='_compute_available_product_ids',
        string="Available Products"
    )
    branch_id = fields.Many2one('res.partner', domain="[('parent_id','=', partner_id), ('is_company','=', False)]")
    hospital_id = fields.Many2one('res.partner')
    branch_ref = fields.Char(compute="_compute_branch_ref", inverse="_inverse_branch_ref", store=True)
    replacement_ids = fields.One2many('product.replacement', 'sale_order_id')
    replacement_count = fields.Integer(compute='_compute_replacement_count')

    delivery_rep_id = fields.Many2one(
    'hr.employee',
    string='Delivery Representative'
    )
    delivery_order = fields.Char(string='أمر التوريد')
    currency_id = fields.Many2one('res.currency')
    is_army_customer = fields.Boolean(compute='_compute_is_army_customer', store=True)

    @api.depends('partner_id')
    def _compute_is_army_customer(self):
        for rec in self:
            rec.is_army_customer = rec.partner_id.category_id.filtered(lambda c: c.category_type == 'army_customer')

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        for rec in self:
            immediate_payment = self.env['account.payment.term'].search(
                [('line_ids.nb_days', '=', 0)],
                limit=1
            )
            if rec.is_army_customer:
                rec.payment_term_id = immediate_payment

    @api.onchange('currency_id','order_line.product_uom_qty','order_line.price_unit')
    def _onchange_currency_id(self):
        for order in self:
            if not order.currency_id:
                continue

            for line in order.order_line:
                if not line.product_id:
                    continue

                line.base_price_unit = line.price_unit
                base_price = line.base_price_unit or line.price_unit
                order_origin_currency = order._origin.currency_id
                order_currency = order.currency_id

                new_price = order_origin_currency._convert(
                    base_price,
                    order_currency,
                    order.company_id,
                    order.date_order or fields.Date.today()
                )
                line.price_unit = new_price

    def write(self, vals):
        res = super().write(vals)
        for order in self:
            if 'analytic_account_id' in vals:
                distribution = {}
                if order.analytic_account_id:
                    distribution = {
                        str(order.analytic_account_id.id): 100.0
                    }
                for line in order.order_line.filtered(lambda l: not l.display_type):
                    line.analytic_distribution = distribution
        return res

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for order in self:
            distribution = False
            if order.analytic_account_id:
                distribution = {
                    str(order.analytic_account_id.id): 100.0
                }

            for line in order.order_line.filtered(lambda l: not l.display_type):
                line.analytic_account_id = order.analytic_account_id
                line.analytic_distribution = distribution

    def _compute_replacement_count(self):
        for rec in self:
            rec.replacement_count = len(rec.replacement_ids)

    @api.onchange('hospital_id')
    def _onchange_hospital_id(self):
        self.branch_id = self.hospital_id.parent_id.id
        self.partner_id = self.branch_id.parent_id.id if self.branch_id else False

    def _inverse_branch_ref(self):
        pass

    @api.depends("hospital_id")
    def _compute_branch_ref(self):
        for rec in self:
            if rec.hospital_id:
                rec.branch_ref = rec.hospital_id.ref or ""
            else:
                rec.branch_ref = False

    @api.depends('contract_ids')
    def _compute_contract_no(self):
        for rec in self:
            rec.contract_no = ', '.join(
                [c for c in rec.contract_ids.mapped('contract_no') if c]
            )
    @api.depends('contract_ids', 'contract_ids.line_ids.product_id')
    def _compute_available_product_ids(self):
        for rec in self:
            if rec.contract_ids:
                rec.available_product_ids = rec.contract_ids.mapped('line_ids.product_id')
            else:
                rec.available_product_ids = self.env['product.product'].search([])

    @api.onchange('contract_ids')
    def _onchange_contract_ids(self):
        if self.contract_ids:
            logistics_lines = []
            allowed_products = self.contract_ids.mapped('line_ids.product_id')

            for line in self.order_line.filtered(lambda l: l.product_id and l.product_id not in allowed_products):
                line.product_id = False

            for contract_line in self.contract_ids.mapped('line_ids'):
                logistics_lines.append((0, 0, {
                    'product_id': contract_line.product_id.id,
                    'remaining_qty': contract_line.remaining_quantity,
                    'contract_line_id': contract_line.id,
                }))

            self.logistics_line_ids = [(5, 0, 0)] + logistics_lines
        else:
            self.order_line.product_id = False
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

            if not order.analytic_account_id:
                raise ValidationError(_("Please set Analytic Account before confirming the sales order."))

            for line in order.order_line.filtered(lambda l: not l.display_type):
                if not line.analytic_distribution:
                    raise ValidationError(
                        _("You must set Analytic Distribution for product %s")
                        % line.product_id.display_name
                    )

            # Lot Number is optional in quotation, but required before confirming the sale order
            for line in order.order_line.filtered(
                lambda l: not l.display_type and l.product_id and l.product_id.type != 'service'
            ):
                if not line.lot_id:
                    raise ValidationError(
                        _("Please set Lot Number for product %s before confirming the sales order.")
                        % line.product_id.display_name
                    )

            if not order.contract_ids:
                contracts = self.env['contract.management'].search([
                    ('contract_type', '=', 'customer'),
                    ('partner_id', '=', order.partner_id.id),
                    ('expiry_state', '!=', 'expired'),
                ])
                if contracts:
                    order.contract_ids = [(6, 0, contracts.ids)]

            if order.contract_ids.filtered(lambda c: c.expiry_state == 'expired'):
                raise ValidationError(_("One of the selected contracts is expired."))

            if order.contract_ids:
                for line in order.order_line.filtered(lambda l: not l.display_type):
                    line._check_contract_quantity()

            order.order_line.write({
                'posted_on': fields.Datetime.now()
            })

        res = super().action_confirm()

        for order in self:
            for picking in order.picking_ids.filtered(lambda p: p.state not in ['done', 'cancel']):
                for move in picking.move_ids:
                    sol = order.order_line.filtered(lambda l: l.product_id == move.product_id)[:1]
                    if not sol or not sol.lot_id:
                        continue

                    move.move_line_ids.unlink()

                    self.env['stock.move.line'].create({
                        'move_id': move.id,
                        'picking_id': picking.id,
                        'product_id': move.product_id.id,
                        'product_uom_id': move.product_uom.id,
                        'qty_done': move.product_uom_qty or 1,
                        'location_id': move.location_id.id,
                        'location_dest_id': move.location_dest_id.id,
                        'lot_id': sol.lot_id.id,
                    })
                    for line in order.order_line:
                        move.write({
                            'price_unit': line.price_unit
                        })

        self.picking_ids.write({
            'state': 'draft'
        })

        for order in self:
            if order.contract_ids:
                order.contract_ids.mapped('line_ids')._compute_consumed_quantity()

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

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()

        vals.update({
            'branch_id': self.branch_id.id,
            'hospital_id': self.hospital_id.id,
            'contract_ids': [(6, 0, self.contract_ids.ids)],
        })

        return vals


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    product_id = fields.Many2one(
        'product.product',
        string='Product',
        # domain="[('id', 'in', order_id.available_product_ids)]",
        required=True,
        change_default=True,
        ondelete='restrict',
        check_company=True,
    )

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )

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
    contract_id = fields.Many2one(
        'contract.management',
        string="Contract",
        domain="[('id', 'in', order_id.contract_ids)]"
    )
    cost_price = fields.Float(string="Cost Price", compute="_compute_cost_price", store=True)
    has_skip_prices_validation = fields.Boolean(compute='_compute_has_skip_prices_validation')
    lot_id = fields.Many2one(
        'stock.lot',
        string='Lot',
        domain="[('product_id', '=', product_id)]"
    )
    logistic_line_ids = fields.One2many(
        'sale.logistics.line',
        'sale_line_id',
        string="Logistics"
    )
    qty_to_delivery = fields.Float(
        string="Quantity To Deliver",
        default=0.0
    )
    base_price_unit = fields.Float("Base Price")

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for line in self:
            if line.analytic_account_id:
                line.analytic_distribution = {
                    str(line.analytic_account_id.id): 100.0
                }
            else:
                line.analytic_distribution = False

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            if (
                line.order_id
                and line.order_id.analytic_account_id
                and not line.display_type
                and not line.analytic_distribution
            ):
                line.analytic_account_id = line.order_id.analytic_account_id
                line.analytic_distribution = {
                    str(line.order_id.analytic_account_id.id): 100.0
                }
        return lines

    @api.constrains('lot_id')
    def _prepare_logistic_lines(self):
        fields_to_copy = [
            'product_id',
            'remaining_qty',
            'contract_line_id',
            'length',
            'width',
            'height',
            'carton_qty',
            'carton_weight',
            'target_vacancy',
            'info',
        ]

        for line in self:
            line.logistic_line_ids.unlink()
            line.order_id.logistics_line_ids.unlink()

            if not line.product_id or not line.lot_id:
                continue

            purchase_lines = self.env['purchase.logistics.line'].search([
                ('lot_ids', 'in', line.lot_id.id)
            ])

            vals_list = []

            for pl in purchase_lines:
                vals = {}

                for f in fields_to_copy:
                    field = pl._fields[f]
                    value = pl[f]

                    if field.type == 'many2one':
                        value = value.id if value else False

                    vals[f] = value

                vals['sale_line_id'] = line.id
                vals['order_id'] = line.order_id.id

                vals_list.append(vals)

            if vals_list:
                self.env['sale.logistics.line'].create(vals_list)

    def write(self, vals):
        res = super().write(vals)

        if 'lot_id' in vals:
            for line in self:
                order = line.order_id

                if order.state not in ['sale', 'done']:
                    continue

                if not line.product_id:
                    continue

                for picking in order.picking_ids.filtered(lambda p: p.state not in ['done', 'cancel']):
                    moves = picking.move_ids.filtered(
                        lambda m: m.product_id == line.product_id
                    )

                    for move in moves:
                        if move.move_line_ids:
                            move.move_line_ids.write({
                                'lot_id': line.lot_id.id if line.lot_id else False
                            })

        return res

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
            if not line.order_id.contract_ids:
                continue

            contract_lines = self.env['contract.management.line'].search([
                ('product_id', '=', line.product_id.id),
                ('contract_id', 'in', line.order_id.contract_ids.ids),
            ])

            if not contract_lines:
                raise ValidationError(
                    _("Product '%s' is not listed in the selected contracts. Please use only contracted products.")
                    % line.product_id.name
                )

            total_remaining = sum(contract_lines.mapped('remaining_quantity'))

            if line.total_qty > total_remaining:
                raise ValidationError(
                    _("You exceeded the available quantity in selected contracts for product '%s'. Remaining: %s")
                    % (line.product_id.name, total_remaining)
                )

    def _compute_contract_remaining_qty(self):
        for line in self:
            contracts = line.order_id.contract_ids
            if not contracts:
                line.contract_remaining_qty = 0.0
                continue

            contract_lines = self.env['contract.management.line'].search([
                ('contract_id', 'in', contracts.ids),
                ('product_id', '=', line.product_id.id),
            ])

            line.contract_remaining_qty = sum(contract_lines.mapped('remaining_quantity'))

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
    sale_line_id = fields.Many2one('sale.order.line', ondelete='cascade')
    lot_ids = fields.Many2many('stock.lot')
    product_id = fields.Many2one('product.product', string="المنتج")
    remaining_qty = fields.Float(string="الكمية المتبقية")
    contract_line_id = fields.Many2one(
        'contract.management.line',
        string="العقد",
        ondelete='set null',
    )
    length = fields.Float(string="الطول (cm)")
    width = fields.Float(string="العرض (cm)")
    height = fields.Float(string="الارتفاع (cm)")
    carton_qty = fields.Float(string="عدد الكراتين")
    carton_weight = fields.Float(string="وزن الكرتونة (كجم)")

    carton_volume = fields.Float(
        string="حجم الكرتونة (م³)",
        compute='_compute_all', store=True, digits=(12, 6)
    )

    total_volume = fields.Float(
        string="الحجم الكلي (م³)",
        compute='_compute_all', store=True, digits=(12, 5)
    )

    container_type = fields.Selection([
        ('20ft', '20 قدم'),
        ('40ft', '40 قدم'),
        ('40hc', '40 قدم High Cube'),
    ], string="نوع الحاوية المناسب", compute='_compute_all', store=True)

    total_weight = fields.Float(
        string="الوزن الكلي (كجم)",
        compute='_compute_all', store=True
    )

    max_weight = fields.Float(
        string="الحد الأقصى للوزن (كجم)",
        compute='_compute_all', store=True
    )

    containers_needed = fields.Integer(
        string="عدد الحاويات المطلوب",
        compute='_compute_all', store=True
    )

    vacancy_ratio = fields.Float(
        string="نسبة الفراغ في الحاوية",
        compute='_compute_all', store=True, digits=(12, 4)
    )

    empty_volume = fields.Float(
        string="الحجم الفارغ (م³)",
        compute='_compute_all', store=True
    )

    empty_weight = fields.Float(
        string="الوزن الفارغ (كجم)",
        compute='_compute_all', store=True
    )

    remaining_cartons = fields.Float(
        string="عدد الكراتين المتبقية",
        compute='_compute_all', store=True
    )

    complement_cartons = fields.Float(
        string="المتمم للحاوية من كل صنف",
        compute='_compute_all', store=True
    )

    complement_suitable = fields.Char(
        string="الصنف المناسب لإتمام الحاوية",
        compute='_compute_all', store=True
    )

    utilization_ratio = fields.Float(
        string="نسبة الاستغلال التام",
        compute='_compute_all', store=True, digits=(12, 4)
    )

    target_vacancy = fields.Float(
        string="الحد الأقصى المسموح للفراغ %",
        default=5.0
    )

    info = fields.Char(
        string="معلومة",
        default="لكل منتج علي حدي"
    )

    @api.depends(
        'length', 'width', 'height',
        'carton_qty', 'carton_weight',
        'target_vacancy'
    )
    def _compute_all(self):
        for rec in self:
            if not rec.length or not rec.width or not rec.height or not rec.carton_qty or not rec.carton_weight:
                rec.carton_volume = 0
                rec.total_volume = 0
                rec.container_type = False
                rec.total_weight = 0
                rec.max_weight = 0
                rec.containers_needed = 0
                rec.vacancy_ratio = 0
                rec.empty_volume = 0
                rec.empty_weight = 0
                rec.remaining_cartons = 0
                rec.complement_cartons = 0
                rec.complement_suitable = ''
                rec.utilization_ratio = 0
                continue

            carton_vol = round((rec.length * rec.width * rec.height) / 1_000_000, 6)
            total_vol = carton_vol * rec.carton_qty
            total_weight = rec.carton_weight * rec.carton_qty

            selected_container = False
            containers_needed = 0
            max_weight = 0
            vacancy_ratio = 0
            empty_volume = 0
            empty_weight = 0
            remaining_cartons = 0
            complement_cartons = 0
            complement_suitable = ''
            utilization_ratio = 0

            for container, volume in CONTAINER_VOLUMES.items():
                weight_limit = CONTAINER_MAX_WEIGHT[container]

                needed_by_volume = math.ceil(total_vol / volume) if volume else 0
                needed_by_weight = math.ceil(total_weight / weight_limit) if weight_limit else 0
                needed = max(needed_by_volume, needed_by_weight, 1)

                used_volume_per_container = total_vol / needed
                used_weight_per_container = total_weight / needed

                current_vacancy = ((volume - used_volume_per_container) / volume) * 100 if volume else 0

                if used_volume_per_container <= volume and used_weight_per_container <= weight_limit:
                    selected_container = container
                    containers_needed = needed
                    max_weight = weight_limit
                    vacancy_ratio = current_vacancy
                    empty_volume = max(volume - used_volume_per_container, 0)
                    empty_weight = max(weight_limit - used_weight_per_container, 0)

                    if carton_vol:
                        remaining_cartons = math.floor(empty_volume / carton_vol)
                        complement_cartons = remaining_cartons

                    utilization_ratio = (used_volume_per_container / volume) * 100 if volume else 0
                    break

            rec.carton_volume = carton_vol
            rec.total_volume = total_vol
            rec.container_type = selected_container
            rec.total_weight = total_weight
            rec.max_weight = max_weight
            rec.containers_needed = containers_needed
            rec.vacancy_ratio = vacancy_ratio
            rec.empty_volume = empty_volume
            rec.empty_weight = empty_weight
            rec.remaining_cartons = remaining_cartons
            rec.complement_cartons = complement_cartons
            rec.complement_suitable = complement_suitable
            rec.utilization_ratio = utilization_ratio
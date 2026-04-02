from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import math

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

    @api.onchange('hospital_id')
    def _onchange_hospital_id(self):
        self.branch_id = self.hospital_id.parent_id.id
        self.partner_id = self.branch_id.parent_id.id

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

        for order in self:
            for picking in order.picking_ids.filtered(lambda p: p.state not in ['done', 'cancel']):
                for move in picking.move_ids:
                    sol = order.order_line.filtered(lambda l: l.product_id == move.product_id)
                    if not sol or not sol.lot_ids:
                        continue

                    # مسح القديم
                    move.move_line_ids.unlink()

                    # عمل move_line جديد لكل lot
                    for lot in sol.lot_ids:
                        self.env['stock.move.line'].create({
                            'move_id': move.id,
                            'picking_id': picking.id,
                            'product_id': move.product_id.id,
                            'product_uom_id': move.product_uom.id,
                            'qty_done': 1,  # أو حسب حاجتك
                            'location_id': move.location_id.id,
                            'location_dest_id': move.location_dest_id.id,
                            'lot_id': lot.id,
                        })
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
    lot_ids = fields.Many2many('stock.lot')
    logistic_line_ids = fields.One2many(
        'sale.logistics.line',
        'sale_line_id',
        string="Logistics"
    )

    @api.constrains('product_id')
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

            # 🧹 امسح القديم
            line.logistic_line_ids.unlink()
            line.order_id.logistics_line_ids.unlink()

            if not line.product_id:
                continue

            purchase_lines = self.env['purchase.logistics.line'].search([
                ('product_id', '=', line.product_id.id)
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

                vals['sale_line_id'] = line.id  # مهم جدًا
                vals['order_id'] = line.order_id.id  # مهم جدًا

                vals_list.append(vals)

            if vals_list:
                self.env['sale.logistics.line'].create(vals_list)

    def write(self, vals):
        res = super().write(vals)

        if 'lot_ids' in vals:
            for line in self:
                order = line.order_id
                # نشتغل بس لو confirmed
                if order.state not in ['purchase', 'done']:
                    continue

                for picking in order.picking_ids.filtered(lambda p: p.state != 'cancel'):
                    for move in picking.move_ids.filtered(
                        lambda m: m.product_id == line.product_id
                    ):
                        # الجزئية دي غلط علشان في الشاشة بتاعة stock move بيقول انه استلم حاجات بس stock move line مستلم حاجات تانية
                        # الصح اننا نعدل stock move line وده مش هينفع علشان اتحولت done
                        move.filtered(
                            lambda m: m.product_id == line.product_id
                        ).write({
                            'lot_ids': line.lot_ids.ids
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
    sale_line_id = fields.Many2one('sale.order.line', ondelete='cascade')
    product_id = fields.Many2one('product.product', string="المنتج")
    remaining_qty = fields.Float(string="الكمية المتبقية")
    contract_line_id = fields.Many2one(
        'contract.management.line',
        string="العقد",
        ondelete='set null',
    )
    # ===== بيانات الكرتونة =====
    length = fields.Float(string="الطول (cm)")
    width = fields.Float(string="العرض (cm)")
    height = fields.Float(string="الارتفاع (cm)")
    carton_qty = fields.Float(string="عدد الكراتين")
    carton_weight = fields.Float(string="وزن الكرتونة (كجم)")

    # ===== الحسابات =====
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

            # ===== تحقق من البيانات =====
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

            # ===== حجم الكرتونة =====
            carton_vol = round(
                (rec.length * rec.width * rec.height) / 1_000_000, 6)
            rec.carton_volume = carton_vol

            # ===== الحجم الكلي =====
            total_vol = round(carton_vol * rec.carton_qty, 5)
            rec.total_volume = total_vol

            # ===== الوزن الكلي =====
            total_w = round(rec.carton_weight * rec.carton_qty, 2)
            rec.total_weight = total_w

            # ===== تحديد نوع الحاوية =====
            if total_vol <= CONTAINER_VOLUMES['20ft'] and total_w <= CONTAINER_MAX_WEIGHT['20ft']:
                ctype = '20ft'
            elif total_vol <= CONTAINER_VOLUMES['40ft'] and total_w <= CONTAINER_MAX_WEIGHT['40ft']:
                ctype = '40ft'
            else:
                ctype = '40hc'

            rec.container_type = ctype
            rec.max_weight = CONTAINER_MAX_WEIGHT[ctype]

            # ===== عدد الحاويات =====
            cvol = CONTAINER_VOLUMES[ctype]
            containers = math.ceil(total_vol / cvol) if total_vol else 1
            rec.containers_needed = containers

            # ===== نسبة الفراغ =====
            rec.vacancy_ratio = round(
                1 - (total_vol / (containers * cvol)), 4)

            # ===== الحجم الفارغ =====
            empty_vol = round((containers * cvol) - total_vol, 4)
            rec.empty_volume = empty_vol

            # ===== الوزن الفارغ =====
            rec.empty_weight = round(
                (CONTAINER_MAX_WEIGHT[ctype] * containers) - total_w, 2)

            # ===== الكراتين الممكن تحميلها =====
            max_by_vol = math.floor(cvol / carton_vol) if carton_vol else 0
            max_by_weight = math.floor(
                CONTAINER_MAX_WEIGHT[ctype] / rec.carton_weight) if rec.carton_weight else 0

            max_cartons = min(max_by_vol, max_by_weight)

            rec.remaining_cartons = max(
                0, (containers * max_cartons) - rec.carton_qty)

            # ===== المتمم للحاوية =====
            complement = math.floor(empty_vol / carton_vol) if carton_vol else 0
            rec.complement_cartons = complement

            # ===== صلاحية الصنف لإكمال الحاوية =====
            used_ratio = (
                                 (rec.carton_qty + complement) * carton_vol) / (containers * cvol)

            remaining_pct = 1 - used_ratio
            threshold = (rec.target_vacancy or 5.0) / 100

            if remaining_pct < 0:
                rec.complement_suitable = 'غير مناسب'
            elif remaining_pct <= threshold:
                rec.complement_suitable = 'مناسب'
            else:
                rec.complement_suitable = 'غير مناسب'

            # ===== نسبة الاستغلال =====
            rec.utilization_ratio = round(used_ratio, 4)
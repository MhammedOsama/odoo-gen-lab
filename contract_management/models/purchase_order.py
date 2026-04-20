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


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    contract_ids = fields.Many2many(
        'contract.management',
        string="العقود",
    )
    contract_no = fields.Char(
        compute='_compute_contract_no',
        store=True,
    )
    logistics_line_ids = fields.One2many('purchase.logistics.line', 'order_id', string="Logistics")
    available_product_ids = fields.Many2many('product.product', compute='_compute_available_product_ids')

    # ===== بيانات الشحنة =====
    approval_invoice_no = fields.Char(string="رقم فاتورة الموافقة")
    bill_of_lading_no = fields.Char(string="رقم بوليصة الشحن")
    shipping_company = fields.Char(string="شركة الشحن")
    customs_broker = fields.Char(string="المخلص الجمركي")
    due_date = fields.Date(string="تاريخ الاستحقاق")
    contract_type = fields.Char(string="نوع التعاقد")
    import_approval_no = fields.Char(string="رقم الموافقة الاستيرادية")
    nafeza_no = fields.Char(string="رقم النافذة")

    


    @api.onchange('order_line', 'order_line.product_id', 'order_line.lot_ids')
    def _onchange_order_line_logistics(self):
        self._rebuild_logistics_lines()

    def _rebuild_logistics_lines(self):
        for order in self:
            lines_vals = []

            for line in order.order_line:
                if not line.product_id:
                    continue

                lines_vals.append((0, 0, {
                    'product_id': line.product_id.id,
                    'lot_ids': [(6, 0, line.lot_ids.ids)],
                }))

            # reset + add
            order.logistics_line_ids = [(5, 0, 0)] + lines_vals

    @api.depends('contract_ids')
    def _compute_contract_no(self):
        for rec in self:
            rec.contract_no = ', '.join(
                rec.contract_ids.mapped('contract_no')
            ) if rec.contract_ids else ''

    @api.depends('contract_ids')
    def _compute_available_product_ids(self):
        for rec in self:
            if rec.contract_ids:
                rec.available_product_ids = rec.contract_ids.mapped(
                    'line_ids.product_id')
            else:
                rec.available_product_ids = self.env[
                    'product.product'].search([])

    @api.onchange('contract_ids')
    def _onchange_contract_ids(self):
        logistics_lines = []

        for contract in self.contract_ids:
            if contract.expiry_state == 'expired':
                continue
            for line in contract.line_ids:
                logistics_lines.append((0, 0, {
                    'product_id': line.product_id.id,
                    'remaining_qty': line.remaining_quantity,
                    'contract_line_id': line.id,
                }))

        self.update({
            'order_line': False,
            'logistics_line_ids': [(5, 0, 0)] + logistics_lines,
        })

    def button_confirm(self):
        for order in self:
            expired = order.contract_ids.filtered(
                lambda c: c.expiry_state == 'expired')
            if expired:
                raise ValidationError(
                    _("The following contracts are expired: %s")
                    % ', '.join(expired.mapped('contract_no'))
                )

            is_external_vendor = order.partner_id.category_id.filtered(
                lambda tag: tag.category_type == 'external_vendor'
            )

            if is_external_vendor and not order.contract_ids:
                raise ValidationError(
                    _("You can't confirm purchase order without selecting a contract for an external vendor.")
                )

            if is_external_vendor:
                for line in order.order_line:
                    if not line.lot_ids:
                        raise ValidationError(
                            _("You can't confirm purchase order. You should enter lot")
                        )
                    line._check_contract_quantity()

                if any(not line.carton_qty for line in order.logistics_line_ids):
                    raise ValidationError(
                        _("You can't confirm purchase order. You should enter logistic information for all products")
                    )

        res = super().button_confirm()

        for order in self.filtered(lambda o: o.contract_ids):
            for contract in order.contract_ids:
                contract.line_ids._compute_consumed_quantity()

        return res


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    contract_remaining_qty = fields.Float(
        string="Remaining Qty",
        compute="_compute_contract_remaining_qty"
    )

    def _check_contract_quantity(self):
        for line in self:
            if not line.order_id.contract_ids:
                continue

            found = False
            for contract in line.order_id.contract_ids:
                contract_line = self.env['contract.management.line'].search([
                    ('product_id', '=', line.product_id.id),
                    ('contract_id', '=', contract.id),
                ], limit=1)

                if not contract_line:
                    continue

                found = True

                if contract_line.quantity and line.product_uom_qty > contract_line.remaining_quantity:
                    raise ValidationError(
                        _("You exceeded the contract quantity for product '%s' in contract '%s'. Remaining: %s")
                        % (line.product_id.name, contract.contract_no, contract_line.remaining_quantity)
                    )

            if not found:
                raise ValidationError(
                    _("Product '%s' is not listed in any of the selected contracts.")
                    % line.product_id.name
                )

    def _compute_contract_remaining_qty(self):
        for line in self:
            if not line.order_id.contract_ids:
                line.contract_remaining_qty = 0.0
                continue

            total_remaining = 0.0
            for contract in line.order_id.contract_ids:
                contract_line = self.env['contract.management.line'].search([
                    ('contract_id', '=', contract.id),
                    ('product_id', '=', line.product_id.id),
                ], limit=1)
                if contract_line:
                    total_remaining += contract_line.remaining_quantity

            line.contract_remaining_qty = total_remaining

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        return records

    def write(self, vals):
        return super().write(vals)

class PurchaseLogisticsLine(models.Model):
    _name = "purchase.logistics.line"
    _description = "Purchase Logistics Line"

    order_id = fields.Many2one('purchase.order', ondelete='cascade')
    product_id = fields.Many2one('product.product', string="المنتج")
    lot_ids = fields.Many2many('stock.lot')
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
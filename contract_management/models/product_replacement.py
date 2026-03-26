from odoo import models, fields, api
from odoo.exceptions import UserError

class ProductReplacement(models.Model):
    _name = "product.replacement"
    _description = "Product Replacement"

    name = fields.Char(default="New", readonly=True)
    invoice_id = fields.Many2one('account.move', required=True)
    partner_id = fields.Many2one('res.partner', required=True)
    picking_id = fields.Many2one('stock.picking', required=True)
    line_ids = fields.One2many('product.replacement.line', 'replacement_id')
    difference_amount = fields.Float(compute="_compute_difference", store=True)
    sale_order_id = fields.Many2one('sale.order', string="Sale Order")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Done')
    ], default='draft')
    paid_amount = fields.Float(string="Paid Amount", default=0.0)
    remaining_amount = fields.Float(
        compute="_compute_remaining",
        store=True
    )

    @api.depends('difference_amount', 'paid_amount')
    def _compute_remaining(self):
        for rec in self:
            rec.remaining_amount = rec.difference_amount - rec.paid_amount

    def action_pay(self):
        for rec in self:
            if rec.remaining_amount == 0:
                raise UserError("Nothing to pay")

            # هنا تقدر تعمل popup أو تدفع كله
            rec.paid_amount += rec.remaining_amount

    @api.onchange('sale_order_id')
    def _onchange_sale_order(self):
        if self.sale_order_id:
            lines = [(5, 0, 0)]
            for line in self.sale_order_id.order_line:
                lines.append((0, 0, {
                    'old_product_id': line.product_id.id,
                    'old_qty': line.product_uom_qty,
                    'old_price': line.price_unit,
                }))
            self.line_ids = lines

            # جيب الفاتورة الأساسية
            invoice = self.sale_order_id.invoice_ids.filtered(
                lambda inv: inv.move_type == 'out_invoice'
                            and inv.state == 'posted'
            )[:1]
            self.invoice_id = invoice.id if invoice else False
            picking = self.sale_order_id.picking_ids.filtered(
                lambda p: p.state == 'done'
            )[:1]
            self.picking_id = picking.id if picking else False
            self.partner_id = self.sale_order_id.partner_id.id
        else:
            self.line_ids = [(5, 0, 0)]
            self.invoice_id = False
            self.picking_id = False
            self.partner_id = False

    # ───────── COMPUTE DIFFERENCE ─────────
    @api.depends('line_ids.old_total', 'line_ids.new_total')
    def _compute_difference(self):
        for rec in self:
            total_old = sum(rec.line_ids.mapped('old_total'))
            total_new = sum(rec.line_ids.mapped('new_total'))
            rec.difference_amount = total_new - total_old

    # ───────── CONFIRM ─────────
    def action_confirm(self):
        for rec in self:

            if not rec.line_ids:
                raise UserError("No lines found")

            picking_obj = self.env['stock.picking']

            # 🟢 1. Return OLD products
            return_picking = picking_obj.create({
                'picking_type_id': self.env.ref('stock.picking_type_in').id,
                'location_id': self.env.ref('stock.stock_location_customers').id,
                'location_dest_id': self.env.ref('stock.stock_location_stock').id,
                'origin': rec.name,
                'partner_id': rec.partner_id.id,
                'sale_id': rec.sale_order_id.id,
                'company_id': self.env.company.id,
            })

            # 🟢 2. Deliver NEW products
            delivery_picking = picking_obj.create({
                'picking_type_id': self.env.ref('stock.picking_type_out').id,
                'location_id': self.env.ref('stock.stock_location_stock').id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
                'origin': rec.name,
                'partner_id': rec.partner_id.id,
                'sale_id': rec.sale_order_id.id,
                'company_id': self.env.company.id,
            })

            for line in rec.line_ids:

                # 🔁 Return OLD
                if line.old_qty > 0:

                    self.env['stock.move'].create({
                        'description_picking': line.old_product_id.display_name,
                        'product_id': line.old_product_id.id,
                        'product_uom_qty': line.old_qty,
                        'product_uom': line.old_product_id.uom_id.id,
                        'picking_id': return_picking.id,
                        'location_id': return_picking.location_id.id,
                        'location_dest_id': return_picking.location_dest_id.id,
                        'company_id': self.env.company.id,
                        'manual_lot_name': line.old_lot_name,
                    })

                # 🚚 Deliver NEW
                if line.new_product_id and line.new_qty > 0:

                    self.env['stock.move'].create({
                        'description_picking': line.new_product_id.display_name,
                        'product_id': line.new_product_id.id,
                        'product_uom_qty': line.new_qty,
                        'product_uom': line.new_product_id.uom_id.id,
                        'picking_id': delivery_picking.id,
                        'location_id': delivery_picking.location_id.id,
                        'location_dest_id': delivery_picking.location_dest_id.id,
                        'company_id': self.env.company.id,
                        'manual_lot_name': line.new_lot_name,
                    })

            # ✅ Confirm & Validate
            return_picking.action_confirm()
            return_picking.button_validate()

            delivery_picking.action_confirm()
            delivery_picking.button_validate()

            rec.state = 'done'

    @api.model
    def create(self, vals):
        if isinstance(vals, dict):
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('product.replacement')
        elif isinstance(vals, list):
            for v in vals:
                if v.get('name', 'New') == 'New':
                    v['name'] = self.env['ir.sequence'].next_by_code('product.replacement')
        return super().create(vals)

class ProductReplacementLine(models.Model):
    _name = "product.replacement.line"

    replacement_id = fields.Many2one('product.replacement', required=True)

    old_product_id = fields.Many2one('product.product', required=True)
    old_qty = fields.Float(required=True)
    old_price = fields.Float()
    old_lot_name = fields.Char()

    new_product_id = fields.Many2one('product.product')
    new_qty = fields.Float()
    new_price = fields.Float()
    new_lot_name = fields.Char()

    old_total = fields.Float(compute="_compute_totals", store=True)
    new_total = fields.Float(compute="_compute_totals", store=True)

    # 🟢 Auto price from product
    @api.onchange('new_product_id')
    def _onchange_new_product_id(self):
        for rec in self:
            if rec.new_product_id:
                rec.new_price = rec.new_product_id.product_tmpl_id.list_price or rec.new_product_id.list_price

                # 💡 default qty = old qty
                if not rec.new_qty:
                    rec.new_qty = rec.old_qty
            else:
                rec.new_price = 0.0
                rec.new_qty = 0.0

    # 🟢 لو غير old_qty يحدث new_qty تلقائي
    @api.onchange('old_qty')
    def _onchange_old_qty(self):
        for rec in self:
            if rec.new_product_id and not rec.new_qty:
                rec.new_qty = rec.old_qty

    # 🟢 الحسابات
    @api.depends('old_qty', 'old_price', 'new_qty', 'new_price')
    def _compute_totals(self):
        for rec in self:
            rec.old_total = (rec.old_qty or 0.0) * (rec.old_price or 0.0)
            rec.new_total = (rec.new_qty or 0.0) * (rec.new_price or 0.0)

    # 🟢 Validation مهم
    @api.constrains('old_qty', 'new_qty', 'new_product_id')
    def _check_quantities(self):
        for rec in self:

            if rec.old_qty <= 0:
                raise UserError("Old quantity must be greater than 0")

            if rec.new_qty and rec.new_qty <= 0:
                raise UserError("New quantity must be greater than 0")

            if rec.new_qty and not rec.new_product_id:
                raise UserError("You must select new product")

            if rec.new_product_id and not rec.new_qty:
                raise UserError("You must set quantity for new product")
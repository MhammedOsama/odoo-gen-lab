from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


class ProductReplacement(models.Model):
    _name = "product.replacement"
    _description = "Product Replacement"

    name = fields.Char(default="New", readonly=True)
    invoice_id = fields.Many2one('account.move')
    partner_id = fields.Many2one('res.partner', required=True)
    branch_id = fields.Many2one('res.partner')
    hospital_id = fields.Many2one('res.partner')
    picking_id = fields.Many2one('stock.picking')
    line_ids = fields.One2many('product.replacement.line', 'replacement_id')
    difference_amount = fields.Float(compute="_compute_difference", store=True)
    sale_order_id = fields.Many2one('sale.order', string="Sale Order")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Done')
    ], default='draft')
    paid_amount = fields.Float(string="Paid Amount", default=0.0)
    remaining_amount = fields.Float(compute="_compute_remaining", store=True)

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )
    analytic_distribution = fields.Json(
        string='Analytic Distribution',
        default={}
    )
    analytic_precision = fields.Integer(
        string='Analytic Precision',
        default=2
    )

    @api.depends('difference_amount', 'paid_amount')
    def _compute_remaining(self):
        for rec in self:
            rec.remaining_amount = rec.difference_amount - rec.paid_amount

    def _check_analytic_distribution(self):
        for rec in self:
            if not rec.analytic_distribution:
                raise ValidationError(
                    _("You must set Analytic Distribution for replacement %s")
                    % rec.name
                )

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for rec in self:
            if rec.analytic_account_id:
                rec.analytic_distribution = {
                    str(rec.analytic_account_id.id): 100.0
                }
            else:
                rec.analytic_distribution = {}

            for line in rec.line_ids:
                line.analytic_account_id = rec.analytic_account_id
                line.analytic_distribution = rec.analytic_distribution or {}

    def _create_account_move(self):
        move_obj = self.env['account.move']

        for rec in self:

            if rec.difference_amount == 0:
                continue

            partner = rec.partner_id

            # 🧠 حساب العميل (Receivable)
            receivable_account = partner.property_account_receivable_id

            # 🧠 حساب فرق الاستبدال (اعمله في chart of accounts)
            replacement_account = self.env['account.account'].search([
                ('name', '=', 'Replacement Differences')
            ], limit=1)

            if not replacement_account:
                raise UserError("Please create account: Replacement Differences")

            amount = abs(rec.difference_amount)

            # 🔴 العميل له فلوس (refund)
            if rec.difference_amount < 0:
                lines = [
                    (0, 0, {
                        'account_id': receivable_account.id,
                        'partner_id': partner.id,
                        'credit': amount,
                        'debit': 0.0,
                    }),
                    (0, 0, {
                        'account_id': replacement_account.id,
                        'partner_id': partner.id,
                        'debit': amount,
                        'credit': 0.0,
                    }),
                ]

            # 🟢 العميل عليه فلوس
            else:
                lines = [
                    (0, 0, {
                        'account_id': receivable_account.id,
                        'partner_id': partner.id,
                        'debit': amount,
                        'credit': 0.0,
                    }),
                    (0, 0, {
                        'account_id': replacement_account.id,
                        'partner_id': partner.id,
                        'credit': amount,
                        'debit': 0.0,
                    }),
                ]

            move = move_obj.create({
                'move_type': 'entry',
                'ref': rec.name,
                'partner_id': partner.id,
                'line_ids': lines,
            })

            move.action_post()

    @api.onchange('sale_order_id')
    def _onchange_sale_order(self):
        if self.sale_order_id:
            lines = [(5, 0, 0)]
            for line in self.sale_order_id.order_line:
                old_lot = line.lot_id[:1]
                lines.append((0, 0, {
                    'old_product_id': line.product_id.id,
                    'old_qty': line.product_uom_qty,
                    'old_price': line.price_unit,
                    'old_lot_id': old_lot.id if old_lot else False,
                    'analytic_account_id': self.analytic_account_id.id or False,
                    'analytic_distribution': self.analytic_distribution or {},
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
            self.branch_id = self.sale_order_id.branch_id.id
            self.hospital_id = self.sale_order_id.hospital_id.id
        else:
            self.line_ids = [(5, 0, 0)]
            self.invoice_id = False
            self.picking_id = False
            self.partner_id = False
            self.branch_id = False
            self.hospital_id = False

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
            rec._check_analytic_distribution()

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
                    move = self.env['stock.move'].create({
                        'description_picking': line.old_product_id.display_name,
                        'product_id': line.old_product_id.id,
                        'product_uom_qty': line.old_qty,
                        'product_uom': line.old_product_id.uom_id.id,
                        'picking_id': return_picking.id,
                        'location_id': return_picking.location_id.id,
                        'location_dest_id': return_picking.location_dest_id.id,
                        'company_id': self.env.company.id,
                    })

                    self.env['stock.move.line'].create({
                        'move_id': move.id,
                        'picking_id': return_picking.id,
                        'product_id': line.old_product_id.id,
                        'product_uom_id': line.old_product_id.uom_id.id,
                        'qty_done': line.old_qty,
                        'location_id': return_picking.location_id.id,
                        'location_dest_id': return_picking.location_dest_id.id,
                        'lot_id': line.old_lot_id.id,
                    })

                # 🚚 Deliver NEW
                if line.new_product_id and line.new_qty > 0:
                    move = self.env['stock.move'].create({
                        'description_picking': line.new_product_id.display_name,
                        'product_id': line.new_product_id.id,
                        'product_uom_qty': line.new_qty,
                        'product_uom': line.new_product_id.uom_id.id,
                        'picking_id': delivery_picking.id,
                        'location_id': delivery_picking.location_id.id,
                        'location_dest_id': delivery_picking.location_dest_id.id,
                        'company_id': self.env.company.id,
                    })

                    self.env['stock.move.line'].create({
                        'move_id': move.id,
                        'picking_id': delivery_picking.id,
                        'product_id': line.new_product_id.id,
                        'product_uom_id': line.new_product_id.uom_id.id,
                        'qty_done': line.new_qty,
                        'location_id': delivery_picking.location_id.id,
                        'location_dest_id': delivery_picking.location_dest_id.id,
                        'lot_id': line.new_lot_id.id,
                    })

            # ✅ Confirm & Validate
            # return_picking.with_context(skip_lot_validation=True).action_confirm()
            # return_picking.with_context(skip_lot_validation=True).button_validate()
            #
            # delivery_picking.with_context(skip_lot_validation=True).action_confirm()
            # delivery_picking.with_context(skip_lot_validation=True).button_validate()
            rec._create_account_move()

            rec.state = 'done'

    @api.model
    def create(self, vals):
        for v in vals:
            if v.get('name', 'New') == 'New':
                v['name'] = self.env['ir.sequence'].next_by_code('product.replacement')
        return super().create(vals)
        if isinstance(vals, dict):
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('product.replacement')

            if vals.get('analytic_account_id') and not vals.get('analytic_distribution'):
                vals['analytic_distribution'] = {
                    str(vals['analytic_account_id']): 100.0
                }

        elif isinstance(vals, list):
            for v in vals:
                if v.get('name', 'New') == 'New':
                    v['name'] = self.env['ir.sequence'].next_by_code('product.replacement')

                if v.get('analytic_account_id') and not v.get('analytic_distribution'):
                    v['analytic_distribution'] = {
                        str(v['analytic_account_id']): 100.0
                    }

        records = super().create(vals)

        for rec in records:
            if rec.line_ids:
                rec.line_ids.write({
                    'analytic_account_id': rec.analytic_account_id.id or False,
                    'analytic_distribution': rec.analytic_distribution or {},
                })

        return records

    def write(self, vals):
        if 'analytic_account_id' in vals:
            if vals.get('analytic_account_id'):
                vals['analytic_distribution'] = {
                    str(vals['analytic_account_id']): 100.0
                }
            else:
                vals['analytic_distribution'] = {}

        res = super().write(vals)

        if 'analytic_account_id' in vals or 'analytic_distribution' in vals:
            for rec in self:
                rec.line_ids.write({
                    'analytic_account_id': rec.analytic_account_id.id or False,
                    'analytic_distribution': rec.analytic_distribution or {},
                })

        return res


class ProductReplacementLine(models.Model):
    _name = "product.replacement.line"

    replacement_id = fields.Many2one('product.replacement', required=True)

    old_product_id = fields.Many2one('product.product', required=True)
    old_qty = fields.Float(required=True)
    old_price = fields.Float()
    old_lot_id = fields.Many2one('stock.lot')

    new_product_id = fields.Many2one('product.product')
    new_qty = fields.Float()
    new_price = fields.Float()
    new_lot_id = fields.Many2one(
        'stock.lot',
        domain="[('product_id', '=', new_product_id)]"
    )

    old_total = fields.Float(compute="_compute_totals", store=True)
    new_total = fields.Float(compute="_compute_totals", store=True)

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )
    analytic_distribution = fields.Json(
        string='Analytic Distribution',
        default={}
    )
    analytic_precision = fields.Integer(
        string='Analytic Precision',
        default=2
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('replacement_id'):
                replacement = self.env['product.replacement'].browse(vals['replacement_id'])
                if replacement.exists():
                    vals.setdefault('analytic_account_id', replacement.analytic_account_id.id or False)
                    vals.setdefault('analytic_distribution', replacement.analytic_distribution or {})
        return super().create(vals_list)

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
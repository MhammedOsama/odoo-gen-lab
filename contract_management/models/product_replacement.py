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
    cost_difference_amount = fields.Float(compute="_compute_difference", store=True)
    sale_order_id = fields.Many2one('sale.order', string="Sale Order")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('waiting_replacement', 'Waiting Replacement'),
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
    journal_entry_count = fields.Integer(
        compute="_compute_counts",
        string="Journal Entries"
    )

    picking_count = fields.Integer(
        compute="_compute_counts",
        string="Pickings"
    )

    def _compute_counts(self):
        for rec in self:
            rec.journal_entry_count = self.env['account.move'].search_count([
                ('ref', '=', rec.name)
            ])

            rec.picking_count = self.env['stock.picking'].search_count([
                ('origin', '=', rec.name)
            ])

    def action_view_journal_entries(self):
        self.ensure_one()

        moves = self.env['account.move'].search([
            ('ref', '=', self.name)
        ])

        return {
            'type': 'ir.actions.act_window',
            'name': 'Journal Entries',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', moves.ids)],
        }

    def action_view_pickings(self):
        self.ensure_one()

        pickings = self.env['stock.picking'].search([
            ('origin', '=', self.name)
        ])

        return {
            'type': 'ir.actions.act_window',
            'name': 'Pickings',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', pickings.ids)],
        }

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
    @api.constrains('analytic_account_id')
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

            valid_lines = rec.line_ids.filtered(
                lambda l: (
                        l.old_product_id
                        and l.old_qty > 0
                        and l.new_product_id
                        and l.new_qty > 0
                )
            )

            if not valid_lines:
                continue

            difference_amount = sum(
                (
                        (line.new_product_id.list_price * line.new_qty)
                        - (line.old_product_id.list_price * line.old_qty)
                )
                for line in valid_lines
            )

            if difference_amount == 0:
                continue

            partner = rec.partner_id

            receivable_account = partner.property_account_receivable_id
            payable_account = partner.property_account_payable_id

            replacement_account = self.env['account.account'].search([
                ('name', '=', 'Replacement Differences')
            ], limit=1)

            if not replacement_account:
                raise UserError("Please create account: Replacement Differences")

            amount = abs(difference_amount)
            cost_amount = abs(difference_amount)

            # Refund
            if difference_amount < 0:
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
                    (0, 0, {
                        'account_id': payable_account.id,
                        'partner_id': partner.id,
                        'debit': cost_amount,
                        'credit': 0.0,
                    }),
                    (0, 0, {
                        'account_id': payable_account.id,
                        'partner_id': partner.id,
                        'credit': cost_amount,
                        'debit': 0.0,
                    })
                ]

            # Customer pays difference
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
            cost_total_old = sum(
                line.old_product_id.standard_price * line.old_qty
                for line in rec.line_ids
            )
            cost_total_new = sum(
                line.new_product_id.standard_price * line.new_qty
                for line in rec.line_ids
            )
            rec.cost_difference_amount = cost_total_new - cost_total_old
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

            # check if ANY line has new product
            has_replacement = any(l.new_product_id for l in rec.line_ids)

            # ✅ Create Return Picking (always)
            return_picking = picking_obj.create({
                'picking_type_id': self.env.ref('stock.picking_type_in').id,
                'location_id': self.env.ref('stock.stock_location_customers').id,
                'location_dest_id': self.env.ref('stock.stock_location_stock').id,
                'origin': rec.name,
                'partner_id': rec.partner_id.id,
                'sale_id': rec.sale_order_id.id,
                'company_id': self.env.company.id,
            })

            # create return moves
            for line in rec.line_ids:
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

            # 🔥 CASE 1: Replacement موجود
            if has_replacement:
                delivery_picking = self._create_delivery_picking(rec)

                rec._create_delivery_moves(delivery_picking)
                rec._create_account_move()
                if rec.remaining_amount != 0:
                    rec.state = 'waiting_replacement'
                else:
                    rec.state = 'done'

            # 🔥 CASE 2: Return فقط + Credit
            else:
                rec._create_account_move()  # تعمل رصيد للعميل
                rec.state = 'waiting_replacement'

    def _create_delivery_picking(self, rec):
        return self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_out').id,
            'location_id': self.env.ref('stock.stock_location_stock').id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'origin': rec.name,
            'partner_id': rec.partner_id.id,
            'sale_id': rec.sale_order_id.id,
            'company_id': self.env.company.id,
        })

    def _create_delivery_moves(self, picking):
        for line in self.line_ids:
            if line.new_product_id and line.new_qty > 0:
                move = self.env['stock.move'].create({
                    'description_picking': line.new_product_id.display_name,
                    'product_id': line.new_product_id.id,
                    'product_uom_qty': line.new_qty,
                    'product_uom': line.new_product_id.uom_id.id,
                    'picking_id': picking.id,
                    'location_id': picking.location_id.id,
                    'location_dest_id': picking.location_dest_id.id,
                    'company_id': self.env.company.id,
                })

                self.env['stock.move.line'].create({
                    'move_id': move.id,
                    'picking_id': picking.id,
                    'product_id': line.new_product_id.id,
                    'product_uom_id': line.new_product_id.uom_id.id,
                    'qty_done': line.new_qty,
                    'location_id': picking.location_id.id,
                    'location_dest_id': picking.location_dest_id.id,
                    'lot_id': line.new_lot_id.id,
                })

    def action_complete_replacement(self):
        for rec in self:

            if not any(l.new_product_id for l in rec.line_ids):
                raise UserError("Please add replacement products first")

            delivery_picking = self._create_delivery_picking(rec)

            rec._create_delivery_moves(delivery_picking)

            rec._create_credit_note()  # تخصم من رصيد العميل

            rec.state = 'done'

    def _create_credit_note(self):
        AccountMove = self.env['account.move']

        for rec in self:
            partner = rec.partner_id

            if not partner:
                raise UserError("Customer is required to create credit note")

            valid_lines = rec.line_ids.filtered(
                lambda l: (
                        l.old_product_id
                        and l.old_qty > 0
                        and l.new_product_id
                        and l.new_qty > 0
                )
            )

            if not valid_lines:
                continue

            difference_amount = sum(
                (
                        (line.new_product_id.list_price * line.new_qty)
                        - (line.old_product_id.list_price * line.old_qty)
                )
                for line in valid_lines
            )

            if difference_amount >= 0:
                continue

            replacement_account = self.env['account.account'].search([
                ('name', '=', 'Replacement Differences')
            ], limit=1)

            if not replacement_account:
                raise UserError("Please create account: Replacement Differences")

            receivable_account = partner.property_account_receivable_id
            payable_account = partner.property_account_payable_id

            amount = abs(difference_amount)
            cost_amount = abs(difference_amount)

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
                (0, 0, {
                    'account_id': payable_account.id,
                    'partner_id': partner.id,
                    'debit': cost_amount,
                    'credit': 0.0,
                }),
                (0, 0, {
                    'account_id': payable_account.id,
                    'partner_id': partner.id,
                    'credit': cost_amount,
                    'debit': 0.0,
                }),
            ]

            move = AccountMove.create({
                'move_type': 'entry',
                'partner_id': rec.partner_id.id,
                'invoice_date': fields.Date.today(),
                'ref': rec.name,
                'line_ids': lines,
            })

            move.action_post()



    @api.model
    def create(self, vals):
        for v in vals:
            if v.get('name', 'New') == 'New':
                v['name'] = self.env['ir.sequence'].next_by_code('product.replacement')
        return super().create(vals)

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
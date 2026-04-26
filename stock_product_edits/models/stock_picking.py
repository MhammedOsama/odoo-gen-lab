from odoo import models, _, fields, api
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    stock_picking_id = fields.Many2one(
        'stock.picking',
        string='Stock Picking',
        readonly=True,
        copy=False,
    )


class StockPicking(models.Model):
    _inherit = "stock.picking"

    ACCOUNTANT_EMAIL = "mohamed.accountant@company.com"

    credit_note_id = fields.Many2one(
        'account.move',
        string="Credit Note",
        readonly=True,
        copy=False,
    )
    credit_note_created = fields.Boolean(
        string="Credit Note Created",
        default=False,
        copy=False,
    )
    need_approval = fields.Boolean(compute='_compute_need_approval')
    has_approval = fields.Boolean()
    approval_no = fields.Char()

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
    account_move_created = fields.Boolean(default=False, copy=False)

    journal_entry_ids = fields.One2many(
        'account.move',
        'stock_picking_id',
        string='Journal Entries',
        readonly=True,
    )
    journal_entry_count = fields.Integer(
        string='Journal Entries Count',
        compute='_compute_journal_entry_count',
    )

    @api.depends('journal_entry_ids', 'origin')
    def _compute_journal_entry_count(self):
        for rec in self:
            moves = rec.journal_entry_ids

            if rec.origin and 'Return of ' in rec.origin:
                original_name = rec.origin.replace('Return of ', '', 1).strip()
                original_picking = self.env['stock.picking'].search([
                    ('name', '=', original_name)
                ], limit=1)

                if original_picking:
                    moves |= original_picking.journal_entry_ids

            rec.journal_entry_count = len(moves)

    def action_view_journal_entries(self):
        self.ensure_one()

        moves = self.journal_entry_ids

        if self.origin and 'Return of ' in self.origin:
            original_name = self.origin.replace('Return of ', '', 1).strip()
            original_picking = self.env['stock.picking'].search([
                ('name', '=', original_name)
            ], limit=1)

            if original_picking:
                moves |= original_picking.journal_entry_ids

        moves = moves.sorted('id')
        action = self.env.ref('account.action_move_journal_line').read()[0]

        if not moves:
            return False

        if len(moves) == 1:
            action['views'] = [(self.env.ref('account.view_move_form').id, 'form')]
            action['res_id'] = moves.id
            action['domain'] = []
        else:
            action['domain'] = [('id', 'in', moves.ids)]
            action['views'] = [
                (self.env.ref('account.view_move_tree').id, 'list'),
                (self.env.ref('account.view_move_form').id, 'form'),
            ]

        return action

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for picking in self:
            distribution = False
            if picking.analytic_account_id:
                distribution = {
                    str(picking.analytic_account_id.id): 100.0
                }

            picking.analytic_distribution = distribution

            for move in picking.move_ids:
                move.analytic_account_id = picking.analytic_account_id
                move.analytic_distribution = distribution

    @api.onchange('analytic_distribution')
    def _onchange_analytic_distribution(self):
        for picking in self:
            distribution = picking.analytic_distribution or {}
            if distribution and len(distribution) == 1:
                analytic_id = list(distribution.keys())[0]
                picking.analytic_account_id = int(analytic_id)
            else:
                picking.analytic_account_id = False

    def write(self, vals):
        res = super().write(vals)

        for picking in self:
            if 'analytic_account_id' in vals:
                distribution = False
                if picking.analytic_account_id:
                    distribution = {
                        str(picking.analytic_account_id.id): 100.0
                    }

                if picking.analytic_distribution != distribution:
                    super(StockPicking, picking).write({
                        'analytic_distribution': distribution
                    })

                for move in picking.move_ids:
                    move.write({
                        'analytic_account_id': picking.analytic_account_id.id if picking.analytic_account_id else False,
                        'analytic_distribution': distribution,
                    })

            elif 'analytic_distribution' in vals:
                distribution = picking.analytic_distribution or {}
                analytic_id = False
                if distribution and len(distribution) == 1:
                    analytic_id = int(list(distribution.keys())[0])

                if picking.analytic_account_id.id != analytic_id:
                    super(StockPicking, picking).write({
                        'analytic_account_id': analytic_id
                    })

                for move in picking.move_ids:
                    move.write({
                        'analytic_account_id': analytic_id,
                        'analytic_distribution': distribution or False,
                    })

        return res

    def action_approve(self):
        for rec in self:
            if not self.env.context.get('skip_validation') and not rec.approval_no:
                raise ValidationError(_("You should enter approval number"))
            rec.has_approval = True
            for move in rec.move_ids:
                move.lot_ids.write({
                    'has_approval': rec.has_approval,
                    'need_approval': rec.need_approval,
                })

    @api.depends('picking_type_id', 'partner_id')
    def _compute_need_approval(self):
        for rec in self:
            rec.need_approval = False
            if rec.picking_type_id.code == 'incoming' and rec.partner_id.category_id.mapped('category_type') == ['external_vendor']:
                rec.need_approval = True

    def _get_or_create_manual_lot(self, move):
        self.ensure_one()
        stock_lot = self.env['stock.lot']

        lot_name = (move.manual_lot_name or '').strip()
        if not lot_name:
            return False

        lot = stock_lot.search([
            ('name', '=', lot_name),
            ('product_id', '=', move.product_id.id),
            ('company_id', 'in', [False, self.company_id.id]),
        ], limit=1)

        if not lot:
            raise ValidationError(_(
                "Lot '%s' already exists or must be created manually.\n"
                "Please select an existing lot."
            ) % lot_name)

        if move.manual_expiry_date:
            lot.expiration_date = move.manual_expiry_date

        return lot

    

    def _apply_manual_lot_on_move_lines(self):
        for picking in self:
            for move in picking.move_ids:
                if not move.product_id or not move.manual_lot_name:
                    continue

                if move.product_id.tracking not in ('lot', 'serial'):
                    continue

                lot = picking._get_or_create_manual_lot(move)
                if not lot:
                    continue

                target_mls = move.move_line_ids
                qty_to_set = move.product_uom_qty or 0.0

                if target_mls:
                    for ml in target_mls:
                        ml.write({
                            'lot_id': lot.id,
                            'lot_name': False,
                            'qty_done': qty_to_set,
                        })
                else:
                    self.env['stock.move.line'].create({
                        'picking_id': picking.id,
                        'move_id': move.id,
                        'company_id': picking.company_id.id,
                        'product_id': move.product_id.id,
                        'product_uom_id': move.product_uom.id,
                        'location_id': move.location_id.id,
                        'location_dest_id': move.location_dest_id.id,
                        'lot_id': lot.id,
                        'qty_done': qty_to_set,
                    })

    def _is_picking_customer_return(self, picking):
        return (
            picking.location_id.usage == 'customer' and
            picking.location_dest_id.usage == 'internal'
        )

    def _is_customer_return(self):
        self.ensure_one()
        return (
            self.state == 'done'
            and self.picking_type_id.code == 'incoming'
            and self.origin
            and 'Return of' in self.origin
        )

    def _get_accountant_user(self):
        email = (self.ACCOUNTANT_EMAIL or '').strip()
        if not email:
            return self.env['res.users']

        user = self.env['res.users'].search([
            ('email', '=', email)
        ], limit=1)

        if not user:
            user = self.env['res.users'].search([
                ('partner_id.email', '=', email)
            ], limit=1)

        return user

    def _notify_specific_accountant_inbox(self):
        accountant_user = self._get_accountant_user()
        if not accountant_user or not accountant_user.partner_id:
            return

        for picking in self:
            if not picking._is_customer_return():
                continue

            body = _(
                "Customer return <b>%s</b> has been completed. "
                "Please review it and create a credit note if applicable."
            ) % picking.name

            existing_message = self.env['mail.message'].search([
                ('model', '=', 'stock.picking'),
                ('res_id', '=', picking.id),
                ('message_type', '=', 'comment'),
                ('body', '=', body),
            ], limit=1)

            if existing_message:
                continue

            picking.message_post(
                body=body,
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )

    def _create_accountant_activity(self):
        accountant_user = self._get_accountant_user()
        if not accountant_user:
            return

        activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        if not activity_type:
            return

        model_id = self.env['ir.model']._get_id('stock.picking')

        for picking in self:
            if not picking._is_customer_return():
                continue

            existing_activity = self.env['mail.activity'].search([
                ('res_model_id', '=', model_id),
                ('res_id', '=', picking.id),
                ('user_id', '=', accountant_user.id),
                ('summary', '=', 'Customer Return Review'),
            ], limit=1)

            if existing_activity:
                continue

            self.env['mail.activity'].create({
                'activity_type_id': activity_type.id,
                'summary': 'Customer Return Review',
                'note': _(
                    "Customer return %s has been completed. "
                    "Please review and create a credit note if applicable."
                ) % picking.name,
                'user_id': accountant_user.id,
                'res_id': picking.id,
                'res_model_id': model_id,
                'date_deadline': fields.Date.today(),
            })

    def _get_related_sale_order(self):
        self.ensure_one()

        if self.sale_id:
            return self.sale_id

        sale_lines = self.move_ids.mapped('sale_line_id')
        if sale_lines:
            return sale_lines[0].order_id

        original_picking_name = (self.origin or '').replace('Return of ', '', 1).strip()

        if original_picking_name:
            original_picking = self.env['stock.picking'].sudo().search([
                ('name', '=', original_picking_name)
            ], limit=1)

            if original_picking:
                if original_picking.sale_id:
                    return original_picking.sale_id

                original_sale_lines = original_picking.move_ids.mapped('sale_line_id')
                if original_sale_lines:
                    return original_sale_lines[0].order_id

        return self.env['sale.order']

    def _get_related_invoice(self):
        self.ensure_one()

        sale_order = self._get_related_sale_order()

        if sale_order:
            invoices = sale_order.sudo().invoice_ids.filtered(
                lambda m: m.move_type == 'out_invoice' and m.state == 'posted'
            )
            if invoices:
                return invoices[:1]

        original_picking_name = (self.origin or '').replace('Return of ', '', 1).strip()

        if original_picking_name:
            invoice = self.env['account.move'].sudo().search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                '|',
                ('invoice_origin', 'ilike', original_picking_name),
                ('ref', 'ilike', original_picking_name),
            ], limit=1)

            if invoice:
                return invoice

        customer = self.partner_id

        if customer:
            invoice = self.env['account.move'].sudo().search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('partner_id', '=', customer.id),
            ], order='invoice_date desc, id desc', limit=1)

            if invoice:
                return invoice

        return self.env['account.move']

    def _get_done_qty_from_move(self, move):
        return sum(move.move_line_ids.mapped('qty_done')) or move.product_uom_qty or 0.0

    def _prepare_credit_note_lines(self, invoice):
        self.ensure_one()
        line_vals_list = []

        invoice_lines = invoice.invoice_line_ids.filtered(lambda l: not l.display_type)

        for move in self.move_ids:
            qty = self._get_done_qty_from_move(move)
            if not qty:
                continue

            matched_invoice_line = invoice_lines.filtered(
                lambda l: move.sale_line_id and move.sale_line_id in l.sale_line_ids
            )[:1]

            if not matched_invoice_line:
                matched_invoice_line = invoice_lines.filtered(
                    lambda l: l.product_id.id == move.product_id.id
                )[:1]

            if not matched_invoice_line:
                raise ValidationError(_(
                    "No matching invoice line found for product: %s"
                ) % (move.product_id.display_name or ''))

            line_vals_list.append((0, 0, {
                'product_id': matched_invoice_line.product_id.id,
                'name': matched_invoice_line.name or move.product_id.display_name,
                'quantity': qty,
                'price_unit': matched_invoice_line.price_unit,
                'tax_ids': [(6, 0, matched_invoice_line.tax_ids.ids)],
            }))

        return line_vals_list

    def _create_credit_note_for_return(self):
        for picking in self:
            if not picking._is_customer_return():
                continue

            if picking.credit_note_created or picking.credit_note_id:
                continue

            invoice = picking._get_related_invoice()

            if invoice:
                line_vals = picking._prepare_credit_note_lines(invoice)
                partner_id = invoice.partner_id.id
                currency_id = invoice.currency_id.id
                invoice_user_id = invoice.invoice_user_id.id
                invoice_payment_term_id = invoice.invoice_payment_term_id.id
            else:
                line_vals = []
                for move in picking.move_ids:
                    qty = picking._get_done_qty_from_move(move)
                    if not qty or not move.product_id:
                        continue

                    line_vals.append((0, 0, {
                        'product_id': move.product_id.id,
                        'name': move.product_id.display_name,
                        'quantity': qty,
                        'price_unit': 0.0,
                        'tax_ids': [(6, 0, [])],
                    }))

                partner_id = picking.partner_id.id
                currency_id = self.env.company.currency_id.id
                invoice_user_id = False
                invoice_payment_term_id = False

            if not line_vals:
                picking.message_post(
                    body=_(
                        "No return lines were found, so no credit note was created."
                    ),
                    message_type='comment',
                    subtype_xmlid='mail.mt_comment',
                )
                continue

            credit_note = self.env['account.move'].sudo().create({
                'move_type': 'out_refund',
                'partner_id': partner_id,
                'invoice_origin': picking.name,
                'ref': _('Credit note for return %s') % picking.name,
                'currency_id': currency_id,
                'invoice_user_id': invoice_user_id,
                'invoice_payment_term_id': invoice_payment_term_id,
                'invoice_line_ids': line_vals,
            })

            picking.credit_note_id = credit_note.id
            picking.credit_note_created = True

            if invoice:
                body = _(
                    'Draft credit note <b>%s</b> has been created automatically from the related invoice.'
                ) % (credit_note.name or credit_note.ref)
            else:
                body = _(
                    'Draft credit note <b>%s</b> has been created automatically without a source invoice. '
                    'Price was set to 0, please review it manually.'
                ) % (credit_note.name or credit_note.ref)

            picking.message_post(
                body=body,
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )

    def _is_army_customer(self):
        self.ensure_one()
        return any(tag.name == 'عميل جيش' for tag in self.partner_id.category_id)

    def _action_done(self):
        res = super()._action_done()

        for picking in self:
            if picking.account_move_created:
                continue

            if picking._is_customer_return() and picking._is_army_customer():
                picking._create_return_account_move()
                picking.account_move_created = True

            elif picking.picking_type_id.code == 'outgoing' and picking._is_army_customer():
                picking._create_delivery_account_move()
                picking.account_move_created = True

        return res

    def button_validate(self):
        for picking in self:
            if picking.account_move_created:
                continue

            # ✅ 1) إنشاء move_line علشان الكمية تظهر فورًا
            for move in picking.move_ids:
                if not move.move_line_ids:
                    self.env['stock.move.line'].create({
                        'move_id': move.id,
                        'picking_id': picking.id,
                        'product_id': move.product_id.id,
                        'product_uom_id': move.product_uom.id,
                        'location_id': move.location_id.id,
                        'location_dest_id': move.location_dest_id.id,
                        'qty_done': move.product_uom_qty,
                    })

            # ✅ 2) الموافقات
            if not picking.need_approval:
                picking.with_context(skip_validation=True).action_approve()

            # ✅ 3) Analytic Validation
            for move in picking.move_ids:
                if not move.analytic_distribution:
                    raise ValidationError(
                        _("You must set Analytic Distribution for product %s")
                        % move.product_id.display_name
                    )

            # ✅ 4) اللوت يفضل إجباري (زي ما إنت عايز)
            for move in picking.move_ids:
                if move.product_id and move.product_id.tracking in ('lot', 'serial'):
                    if not self.env.context.get('skip_lot_validation'):
                        if not move.manual_lot_name:
                            raise ValidationError(
                                _("Please set Lot for product: %s")
                                % move.product_id.display_name
                            )

            # ✅ 5) تطبيق اللوت بعد إدخاله
            picking._apply_manual_lot_on_move_lines()

        res = super().button_validate()

        done_returns = self.filtered(lambda p: p._is_customer_return())
        army_returns = done_returns.filtered(lambda p: p._is_army_customer())
        normal_returns = done_returns - army_returns

        if normal_returns:
            normal_returns._create_credit_note_for_return()
            normal_returns._notify_specific_accountant_inbox()
            normal_returns._create_accountant_activity()

        return res


    def _create_return_account_move(self):
        for picking in self:
            partner = picking.partner_id
            if not partner:
                continue

            lines = []

            for move in picking.move_ids:
                price = move.origin_returned_move_id.price_unit or move.price_unit or 0.0
                qty = picking._get_done_qty_from_move(move)
                amount = price * qty

                if not amount:
                    continue

                receivable = partner.property_account_receivable_id
                income = (
                    move.product_id.property_account_income_id
                    or move.product_id.categ_id.property_account_income_categ_id
                )

                lines.append((0, 0, {
                    'account_id': receivable.id,
                    'partner_id': partner.id,
                    'credit': amount,
                    'debit': 0.0,
                }))

                lines.append((0, 0, {
                    'account_id': income.id,
                    'partner_id': partner.id,
                    'debit': amount,
                    'credit': 0.0,
                }))

            if lines:
                account_move = self.env['account.move'].create({
                    'move_type': 'entry',
                    'ref': picking.name,
                    'partner_id': partner.id,
                    'stock_picking_id': picking.id,
                    'line_ids': lines,
                })
                account_move.action_post()

    def _create_delivery_account_move(self):
        for picking in self:
            partner = picking.partner_id
            if not partner:
                continue

            lines = []

            for move in picking.move_ids:
                price = move.price_unit or 0.0
                qty = move.quantity or move.product_uom_qty or self._get_done_qty_from_move(move)
                amount = price * qty

                if not amount:
                    continue

                receivable = partner.property_account_receivable_id
                income = (
                    move.product_id.property_account_income_id
                    or move.product_id.categ_id.property_account_income_categ_id
                )

                lines.append((0, 0, {
                    'account_id': receivable.id,
                    'partner_id': partner.id,
                    'debit': amount,
                    'credit': 0.0,
                }))

                lines.append((0, 0, {
                    'account_id': income.id,
                    'partner_id': partner.id,
                    'credit': amount,
                    'debit': 0.0,
                }))

            if lines:
                move = self.env['account.move'].create({
                    'move_type': 'entry',
                    'ref': picking.name,
                    'partner_id': partner.id,
                    'stock_picking_id': picking.id,
                    'line_ids': lines,
                })
                move.action_post()


class StockMove(models.Model):
    _inherit = "stock.move"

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
    serial_number_display = fields.Char(
        string="Serial Numbers",
        compute="_compute_serial_number_display",
    )

    @api.depends('manual_lot_name', 'manual_expiry_date', 'move_line_ids.lot_id', 'move_line_ids.lot_id.expiration_date')
    def _compute_serial_number_display(self):
        for move in self:
            serials = move.move_line_ids.mapped('lot_id.display_name')
            if serials:
                move.serial_number_display = ', '.join(serials)
            elif move.manual_lot_name:
                if move.manual_expiry_date:
                    move.serial_number_display = f"{move.manual_lot_name} - {move.manual_expiry_date}"
                else:
                    move.serial_number_display = move.manual_lot_name
            else:
                move.serial_number_display = False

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
                    super(StockMove, move).write({
                        'analytic_distribution': {
                            str(move.analytic_account_id.id): 100.0
                        }
                    })
                else:
                    super(StockMove, move).write({
                        'analytic_distribution': False
                    })

            elif 'analytic_distribution' in vals:
                distribution = move.analytic_distribution or {}
                if distribution and len(distribution) == 1:
                    analytic_id = int(list(distribution.keys())[0])
                    if move.analytic_account_id.id != analytic_id:
                        super(StockMove, move).write({
                            'analytic_account_id': analytic_id
                        })
                else:
                    if move.analytic_account_id:
                        super(StockMove, move).write({
                            'analytic_account_id': False
                        })

        return res
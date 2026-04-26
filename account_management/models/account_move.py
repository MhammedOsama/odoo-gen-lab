from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account',
    )
    product_image = fields.Binary(string="Image")
    product_image_filename = fields.Char(string="Image Filename")
    upload = fields.Boolean()
    upload_date = fields.Date()
    upload_attachment_ids = fields.Many2many(
        'ir.attachment',
        'account_move_upload_attachment_rel',
        'move_id',
        'attachment_id',
        string="Upload Attachments",
        copy=False,
    )

    inspection = fields.Boolean()
    inspection_date = fields.Date()
    inspection_attachment_ids = fields.Many2many(
        'ir.attachment',
        'account_move_inspection_attachment_rel',
        'move_id',
        'attachment_id',
        string="Inspection Attachments",
        copy=False,
    )

    review = fields.Boolean()
    review_date = fields.Date()
    review_attachment_ids = fields.Many2many(
        'ir.attachment',
        'account_move_review_attachment_rel',
        'move_id',
        'attachment_id',
        string="Review Attachments",
        copy=False,
    )

    payment_link = fields.Boolean()
    payment_date = fields.Date()
    payment_attachment_ids = fields.Many2many(
        'ir.attachment',
        'account_move_payment_attachment_rel',
        'move_id',
        'attachment_id',
        string="Payment Attachments",
        copy=False,
    )

    cashing = fields.Boolean()
    cashing_date = fields.Date()
    cashing_attachment_ids = fields.Many2many(
        'ir.attachment',
        'account_move_cashing_attachment_rel',
        'move_id',
        'attachment_id',
        string="Cashing Attachments",
        copy=False,
    )

    entity_name = fields.Char(string="اسم الجهة")
    entity_code = fields.Char(string="كود الجهة")
    invoice_number_ref = fields.Char(string="رقم الفاتورة")
    fund_name = fields.Char(string="الصندوق")
    mini_permission_number = fields.Char(string="رقم الإذن المصغر")
    supply_order_number = fields.Char(string="رقم أمر التوريد")
    supply_duration = fields.Char(string="مدة التوريد")
    receipt_date = fields.Date(string="تاريخ الاستلام")
    supply_order_date = fields.Date(string="تاريخ أمر التوريد")
    form_date = fields.Date(string="تاريخ الاستمارة")
    form_open_date = fields.Date(string="تاريخ فتح الاستمارة")
    form_close_date = fields.Date(string="تاريخ غلق الاستمارة")
    related_invoice_id = fields.Many2one(
        'account.move',
        string="الفاتورة المرتبطة بالاستمارة",
        domain="[('move_type', 'in', ('out_invoice', 'in_invoice'))]"
    )
    payment_number = fields.Char(string="رقم الدفع")
    cvv_number = fields.Char(string="رقم CVV")

    invoice_ref_no = fields.Char(string="رقم الفاتورة")
    shipping_policy_no = fields.Char(string="رقم بوليصة الشحن")
    shipping_company = fields.Char(string="اسم شركة الشحن")
    customs_clearance = fields.Char(string="اسم المستخلص الجمركي")
    due_date_custom = fields.Date(string="تاريخ الاستحقاق")
    contract_type = fields.Selection([
        ('direct', 'مباشر'),
        ('tender', 'مناقصة'),
        ('other', 'أخرى'),
    ], string="نوع التعاقد")
    import_approval_no = fields.Char(string="رقم الموافقة الاستيرادية")

    sales_approved = fields.Boolean(string="Sales Approved", copy=False)
    sales_approved_by = fields.Many2one('res.users', string="Sales Approved By", copy=False)
    sales_approved_date = fields.Datetime(string="Sales Approved Date", copy=False)

    accountant_approved = fields.Boolean(string="Accountant Approved", copy=False)
    accountant_approved_by = fields.Many2one('res.users', string="Accountant Approved By", copy=False)
    accountant_approved_date = fields.Datetime(string="Accountant Approved Date", copy=False)
    bill_collection_id = fields.Many2one(
    'hr.employee',
    string='Bill collection',
    )
    approval_state = fields.Selection([
        ('draft', 'Draft'),
        ('sales', 'Sales Approved'),
        ('accountant', 'Accountant Approved'),
    ], string="Approval State", compute="_compute_approval_state", store=True)
    collected_invoice_ids = fields.Many2many(
        'account.move',
        'account_move_collect_rel',  # relation table
        'new_invoice_id',
        'old_invoice_id',
        string="Collected Invoices"
    )
    merged_into_invoice_id = fields.Many2one(
        'account.move',
        string="Merged Into"
    )
    branch_id = fields.Many2one('res.partner')
    hospital_id = fields.Many2one('res.partner')
    is_merged_invoice = fields.Boolean("Merged Invoice")

    sale_responsible_id = fields.Many2one(
        'hr.employee',
        string='مسؤول البيع',
        compute='_compute_invoice_responsibles',
        store=True,
    )

    picking_responsible_id = fields.Many2one(
        'res.users',
        string='مسؤول الاستلام',
        compute='_compute_invoice_responsibles',
        store=True,
    )

    @api.depends(
        'invoice_line_ids.sale_line_ids.order_id',
        'invoice_line_ids.sale_line_ids.move_ids.picking_id.user_id',
    )
    def _compute_invoice_responsibles(self):
        for move in self:
            sale_orders = move.invoice_line_ids.mapped('sale_line_ids.order_id')
            pickings = move.invoice_line_ids.mapped('sale_line_ids.move_ids.picking_id')

            sale_responsible = False
            sale_order = sale_orders[:1]
            if sale_order and 'delivery_rep_id' in sale_order._fields:
                sale_responsible = sale_order.delivery_rep_id.id or False

            picking = pickings[:1]

            move.sale_responsible_id = sale_responsible
            move.picking_responsible_id = picking.user_id.id if picking and picking.user_id else False


    def action_invoice_deduction(self):
        return {
            'name': 'Apply Deduction',
            'type': 'ir.actions.act_window',
            'res_model': 'invoice.deduction.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'active_ids': self.ids,
            },
        }

    def action_collect_invoices(self):
        if not self:
            raise UserError(_("No invoices selected"))

        # ✅ validations
        partners = self.mapped('partner_id')
        if len(partners) > 1:
            raise UserError(_("All invoices must have the same customer"))

        currencies = self.mapped('currency_id')
        if len(currencies) > 1:
            raise UserError(_("All invoices must have the same currency"))

        states = self.mapped('state')
        if 'draft' in states:
            raise UserError(_("Please post all invoices first"))

        move_types = self.mapped('move_type')
        if any(mt != 'out_invoice' for mt in move_types):
            raise UserError(_("Only customer invoices are allowed"))

        partner = partners[0]

        # ✅ create new (merged) invoice - DRAFT فقط
        new_invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'invoice_date': fields.Date.today(),
            'currency_id': currencies[0].id,
        })
        lines = []
        for inv in self:
            for line in inv.invoice_line_ids:
                lines.append((0, 0, {
                    'product_id': line.product_id.id,
                    'name': line.name,
                    'quantity': line.quantity,
                    'price_unit': line.price_unit,
                    'account_id': line.account_id.id,
                    'tax_ids': [(6, 0, line.tax_ids.ids)],
                    'analytic_distribution': line.analytic_distribution,
                }))
        new_invoice.write({
            'invoice_line_ids': lines
        })
        new_invoice.is_merged_invoice = True
        new_invoice.collected_invoice_ids = [(6, 0, self.ids)]
        for inv in self:
            inv.merged_into_invoice_id = new_invoice.id
        return {
            'type': 'ir.actions.act_window',
            'name': _('Merged Invoice'),
            'res_model': 'account.move',
            'res_id': new_invoice.id,
            'view_mode': 'form',
        }


    def action_register_payment(self):
        for rec in self:
            if not rec.product_image:
                raise ValidationError("You must upload an image before proceeding to payment.")

        return super().action_register_payment()

    @api.depends('sales_approved', 'accountant_approved')
    def _compute_approval_state(self):
        for rec in self:
            if rec.accountant_approved:
                rec.approval_state = 'accountant'
            elif rec.sales_approved:
                rec.approval_state = 'sales'
            else:
                rec.approval_state = 'draft'
                
    def write(self, vals):
        res = super().write(vals)
        for rec in self:
            if 'analytic_account_id' in vals:
                distribution = {
                    str(rec.analytic_account_id.id): 100.0
                }
                for line in rec.invoice_line_ids.filtered(lambda l: not l.display_type or l.display_type == 'product'):
                    line.analytic_distribution = distribution
        return res

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for move in self:
            distribution = {}
            if move.analytic_account_id:
                distribution = {str(move.analytic_account_id.id): 100.0}

            for line in move.invoice_line_ids.filtered(lambda l: not l.display_type):
                line.analytic_distribution = distribution

    def _is_admin_user(self):
        return self.env.user.has_group('base.group_system')

    def _tracking_fields_list(self):
        return [
            'upload', 'upload_date', 'upload_attachment_ids',
            'inspection', 'inspection_date', 'inspection_attachment_ids',
            'payment_link', 'payment_date', 'payment_attachment_ids',
            'review', 'review_date', 'review_attachment_ids',
            'cashing', 'cashing_date', 'cashing_attachment_ids',
        ]

    def _required_tracking_header_fields(self):
        return {
            'entity_name': _("اسم الجهة"),
            'entity_code': _("كود الجهة"),
            'invoice_number_ref': _("رقم الفاتورة"),
            'fund_name': _("الصندوق"),
            'mini_permission_number': _("رقم الإذن المصغر"),
            'supply_order_number': _("رقم أمر التوريد"),
            'supply_duration': _("مدة التوريد"),
            'receipt_date': _("تاريخ الاستلام"),
            'supply_order_date': _("تاريخ أمر التوريد"),
        }

    def _check_required_header_before_tracking(self, vals):
        tracking_keys = ['upload', 'inspection', 'payment_link', 'review', 'cashing']

        for rec in self:
            wants_tracking = any(vals.get(key) for key in tracking_keys)

            if not wants_tracking:
                continue

            missing_fields = []
            required_fields = self._required_tracking_header_fields()

            for field_name, field_label in required_fields.items():
                value = vals.get(field_name, rec[field_name])
                if not value:
                    missing_fields.append(field_label)

            if missing_fields:
                raise ValidationError(_(
                    "You must fill all required fields before starting tracking steps.\nMissing fields:\n- %s"
                ) % "\n- ".join(missing_fields))

    def _check_tracking_order(self, vals):
        for rec in self:
            upload = vals.get('upload', rec.upload)
            inspection = vals.get('inspection', rec.inspection)
            payment_link = vals.get('payment_link', rec.payment_link)
            review = vals.get('review', rec.review)
            cashing = vals.get('cashing', rec.cashing)

            if inspection and not upload:
                raise ValidationError(_("Inspection cannot be set before Upload."))

            if payment_link and not inspection:
                raise ValidationError(_("Payment Link cannot be set before Inspection."))

            if review and not payment_link:
                raise ValidationError(_("Review cannot be set before Payment Link."))

            if cashing and not review:
                raise ValidationError(_("Cashing cannot be set before Review."))

    def _cleanup_tracking_sequence(self, vals):
        if 'upload' in vals and not vals.get('upload'):
            vals.update({
                'inspection': False,
                'inspection_date': False,
                'inspection_attachment_ids': [(5, 0, 0)],
                'payment_link': False,
                'payment_date': False,
                'payment_attachment_ids': [(5, 0, 0)],
                'review': False,
                'review_date': False,
                'review_attachment_ids': [(5, 0, 0)],
                'cashing': False,
                'cashing_date': False,
                'cashing_attachment_ids': [(5, 0, 0)],
            })

        elif 'inspection' in vals and not vals.get('inspection'):
            vals.update({
                'payment_link': False,
                'payment_date': False,
                'payment_attachment_ids': [(5, 0, 0)],
                'review': False,
                'review_date': False,
                'review_attachment_ids': [(5, 0, 0)],
                'cashing': False,
                'cashing_date': False,
                'cashing_attachment_ids': [(5, 0, 0)],
            })

        elif 'payment_link' in vals and not vals.get('payment_link'):
            vals.update({
                'review': False,
                'review_date': False,
                'review_attachment_ids': [(5, 0, 0)],
                'cashing': False,
                'cashing_date': False,
                'cashing_attachment_ids': [(5, 0, 0)],
            })

        elif 'review' in vals and not vals.get('review'):
            vals.update({
                'cashing': False,
                'cashing_date': False,
                'cashing_attachment_ids': [(5, 0, 0)],
            })

        return vals

    def _check_tracking_edit_permissions(self, vals):
        tracking_fields = self._tracking_fields_list()
        if not any(field in vals for field in tracking_fields):
            return

        if self._is_admin_user():
            return

        for rec in self:
            has_saved_tracking_data = any([
                rec.upload, rec.upload_date, rec.upload_attachment_ids,
                rec.inspection, rec.inspection_date, rec.inspection_attachment_ids,
                rec.payment_link, rec.payment_date, rec.payment_attachment_ids,
                rec.review, rec.review_date, rec.review_attachment_ids,
                rec.cashing, rec.cashing_date, rec.cashing_attachment_ids,
            ])
            if has_saved_tracking_data:
                raise UserError(_("Only Administrator can edit tracking data after saving."))


    def action_sales_approve(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_("Sales approval is only allowed in draft state."))

            rec.write({
                'sales_approved': True,
                'sales_approved_by': self.env.user.id,
                'sales_approved_date': fields.Datetime.now(),
            })

    def action_accountant_approve(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_("Accountant approval is only allowed in draft state."))

            rec.write({
                'accountant_approved': True,
                'accountant_approved_by': self.env.user.id,
                'accountant_approved_date': fields.Datetime.now(),
            })

    def action_reset_approvals(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_("You can only reset approvals while invoice is in draft state."))

            rec.write({
                'sales_approved': False,
                'sales_approved_by': False,
                'sales_approved_date': False,
                'accountant_approved': False,
                'accountant_approved_by': False,
                'accountant_approved_date': False,
            })

    def action_post(self):
        if self.env.context.get('skip_accountant_approval'):
            return super().action_post()

        for rec in self:
            if rec.is_merged_invoice:
                raise UserError("You cannot post a merged invoice.")
            if rec.move_type != 'entry':
                if not rec.accountant_approved:
                    raise UserError(_("Accountant approval is required before confirming/posting the invoice."))
        return super().action_post()

class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    lot_ids = fields.Many2many(
        'stock.lot',
        compute="_compute_lot_data",
        string="Lots"
    )
    
    expiration_dates = fields.Char(
        compute="_compute_lot_data",
        string="Expiration Dates"
    )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)

        for line in lines:
            if line.move_id.analytic_account_id and not line.display_type:
                if not line.analytic_distribution:
                    line.write({
                        'analytic_distribution': {
                            str(line.move_id.analytic_account_id.id): 100.0
                        }
                    })

        return lines


    def write(self, vals):
        res = super().write(vals)

        for line in self.filtered(lambda l: not l.display_type):
            if not line.analytic_distribution and line.move_id.analytic_account_id:
                line.analytic_distribution = {
                    str(line.move_id.analytic_account_id.id): 100.0
                }

        return res

    @api.depends('sale_line_ids.move_ids.move_line_ids.lot_id')
    def _compute_lot_data(self):
        for line in self:
            lots = self.env['stock.lot']

            if line.sale_line_ids:
                done_moves = line.sale_line_ids.mapped('move_ids').filtered(
                    lambda m: m.state == 'done'
                )
                lots = done_moves.mapped('move_line_ids.lot_id')

            line.lot_ids = lots
            line.expiration_dates = ', '.join([
                str(lot.expiration_date or lot.use_date or lot.removal_date or '')
                for lot in lots
                if (lot.expiration_date or lot.use_date or lot.removal_date)
            ])
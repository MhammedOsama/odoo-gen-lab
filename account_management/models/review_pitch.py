from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    pitch_used = fields.Boolean(string="Used In Pitch", default=False, copy=False)


class ReviewPitch(models.Model):
    _name = 'review.pitch'
    _description = 'Review Pitch'
    _order = 'form_date desc, id desc'

    name = fields.Char(
        string="Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New')
    )

    form_date = fields.Date(
        string="تاريخ الاستمارة",
        default=fields.Date.context_today,
    )

    open_date = fields.Datetime(string="تاريخ فتح الاستمارة")
    close_date = fields.Datetime(string="تاريخ غلق الاستمارة")

    invoice_id = fields.Many2one(
        'account.move',
        string="رقم الفاتورة",
        domain="[('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('pitch_used', '=', False)]",
    )

    payment_number = fields.Char(string="رقم الدفع")
    cvv_number = fields.Char(string="رقم CVV")

    image_ids = fields.Many2many(
        'ir.attachment',
        'review_pitch_attachment_rel',
        'pitch_id',
        'attachment_id',
        string="الصور",
        copy=False,
    )

    state = fields.Selection([
        ('draft', 'Draft'),
        ('open', 'Open'),
        ('closed', 'Closed'),
        ('confirmed', 'Confirmed'),
    ], string="Status", default='draft')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('review.pitch') or _('New')
        return super().create(vals_list)

    def action_open(self):
        for rec in self:
            if rec.state == 'confirmed':
                raise ValidationError(_("Cannot reopen a confirmed record."))
            rec.state = 'open'
            rec.open_date = fields.Datetime.now()

    def action_close(self):
        for rec in self:
            if rec.state != 'open':
                raise ValidationError(_("Only open records can be closed."))
            rec.state = 'closed'
            rec.close_date = fields.Datetime.now()

    def action_confirm(self):
        for rec in self:
            if rec.state != 'closed':
                raise ValidationError(_("Only closed records can be confirmed."))
            if not rec.invoice_id:
                raise ValidationError(_("Please select an invoice number first."))

            rec.invoice_id.pitch_used = True
            rec.state = 'confirmed'

    def action_reset_to_draft(self):
        for rec in self:
            if rec.invoice_id:
                rec.invoice_id.pitch_used = False
            rec.state = 'draft'
            rec.open_date = False
            rec.close_date = False
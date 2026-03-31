from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class BankGuarantee(models.Model):
    _name = 'bank.guarantee'
    _description = 'Bank Guarantee'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string="رقم خطاب الضمان", required=True, tracking=True)
    certificate_no = fields.Char(string="رقم الشهادة", tracking=True)
    actual_date = fields.Date(string="التاريخ الفعلي")
    guarantee_date = fields.Date(string="تاريخ خطاب الضمان")
    expiry_date = fields.Date(string="تاريخ إنتهاء خطاب الضمان", tracking=True)

    contract_id = fields.Many2one('sale.order', string="رقم العقد")
    partner_id = fields.Many2one('res.partner', string="اسم العميل")

    amount = fields.Monetary(string="مبلغ خطاب الضمان", currency_field='currency_id')
    coverage_amount = fields.Monetary(string="التغطية بخطاب الضمان", currency_field='currency_id')
    coverage_in_words = fields.Char(string="كتابة")
    bank_account_code = fields.Char(string="حساب البنك الخاص بالكود")
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)

    is_full_coverage = fields.Boolean(string="التغطية بالكامل", tracking=True)
    is_reversal = fields.Boolean(string="الرد", tracking=True)

    # حسابات محاسبية
    coverage_account_id = fields.Many2one('account.account', string="حساب تغطية خطاب الضمان", required=True)
    bank_account_id = fields.Many2one('account.account', string="حساب البنك", required=True)
    guarantee_account_id = fields.Many2one('account.account', string="حساب خطاب الضمان", required=True)

    journal_id = fields.Many2one('account.journal', string="اليومية", required=True)

    move_ids = fields.One2many('account.move', 'bank_guarantee_id', string="القيود")
    move_count = fields.Integer(compute='_compute_move_count')

    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('reversed', 'Reversed'),
    ], default='draft', tracking=True)

    @api.depends('move_ids')
    def _compute_move_count(self):
        for rec in self:
            rec.move_count = len(rec.move_ids)

    @api.onchange('contract_id')
    def _onchange_contract_id(self):
        if self.contract_id:
            self.partner_id = self.contract_id.partner_id

    def action_confirm(self):
        for rec in self:
            if rec.state != 'draft':
                raise ValidationError(_("تم التأكيد مسبقاً."))

            moves = []

            # ===== القيد الأول: تغطية خطاب الضمان =====
            if rec.coverage_amount:
                move1 = self.env['account.move'].create({
                    'move_type': 'entry',
                    'journal_id': rec.journal_id.id,
                    'date': rec.actual_date or fields.Date.today(),
                    'ref': _("تغطية خطاب الضمان: %s") % rec.name,
                    'bank_guarantee_id': rec.id,
                    'line_ids': [
                        (0, 0, {
                            'account_id': rec.coverage_account_id.id,
                            'debit': rec.coverage_amount,
                            'credit': 0,
                            'name': _("تغطية خطاب الضمان %s") % rec.name,
                        }),
                        (0, 0, {
                            'account_id': rec.bank_account_id.id,
                            'debit': 0,
                            'credit': rec.coverage_amount,
                            'name': _("تغطية خطاب الضمان %s") % rec.name,
                        }),
                    ],
                })
                move1.action_post()
                moves.append(move1)

            # ===== القيد الثاني: التغطية بالكامل =====
            if rec.is_full_coverage and rec.amount:
                move2 = self.env['account.move'].create({
                    'move_type': 'entry',
                    'journal_id': rec.journal_id.id,
                    'date': rec.actual_date or fields.Date.today(),
                    'ref': _("خطاب الضمان بالكامل: %s") % rec.name,
                    'bank_guarantee_id': rec.id,
                    'line_ids': [
                        (0, 0, {
                            'account_id': rec.guarantee_account_id.id,
                            'debit': rec.amount,
                            'credit': 0,
                            'name': _("خطاب الضمان %s") % rec.name,
                        }),
                        (0, 0, {
                            'account_id': rec.bank_account_id.id,
                            'debit': 0,
                            'credit': rec.amount,
                            'name': _("خطاب الضمان %s") % rec.name,
                        }),
                    ],
                })
                move2.action_post()
                moves.append(move2)

            rec.state = 'confirmed'

    def action_reversal(self):
        for rec in self:
            if rec.state != 'confirmed':
                raise ValidationError(_("لابد أن يكون القيد مؤكد أولاً."))

            if not rec.move_ids:
                raise ValidationError(_("لا يوجد قيود لعكسها."))

            for move in rec.move_ids.filtered(lambda m: m.state == 'posted'):
                reversal = self.env['account.move.reversal'].create({
                    'move_ids': [(4, move.id)],
                    'date': fields.Date.today(),
                    'reason': _("عكس خطاب الضمان: %s") % rec.name,
                    'journal_id': rec.journal_id.id,
                })
                reversal.reverse_moves()

            rec.is_reversal = True
            rec.state = 'reversed'

    def action_view_moves(self):
        return {
            'name': _("القيود المحاسبية"),
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('bank_guarantee_id', '=', self.id)],
        }
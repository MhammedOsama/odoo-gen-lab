from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class BankGuarantee(models.Model):
    _name = 'bank.guarantee'
    _description = 'Bank Guarantee'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    # لو الميثود دي او اللي تحتها نزلوا تحت هيضرب ايرور
    def _default_guarantee_account(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'bank_guarantee.guarantee_account_id'
        )
        return int(param) if param else False

    def _default_coverage_account(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'bank_guarantee.guarantee_coverage_account_id'
        )
        return int(param) if param else False

    ref = fields.Char(default="New", readonly=True, copy=False)
    parent_id = fields.Many2one('bank.guarantee', string="Original Guarantee")
    is_extension = fields.Boolean(string="Extension")
    name = fields.Char(string="رقم خطاب الضمان", required=True, tracking=True)
    certificate_no = fields.Char(string="رقم الشهادة", tracking=True)
    actual_date = fields.Date(string="التاريخ الفعلي")
    guarantee_date = fields.Date(string="تاريخ خطاب الضمان")
    expiry_date = fields.Date(string="تاريخ إنتهاء خطاب الضمان", tracking=True)

    contract_management_id = fields.Many2one('contract.management', string="رقم العقد")
    partner_id = fields.Many2one('res.partner', string="اسم العميل")

    amount = fields.Monetary(string="مبلغ خطاب الضمان", currency_field='currency_id')
    coverage_amount = fields.Monetary(string="التغطية بخطاب الضمان", currency_field='currency_id')
    percentage_amount = fields.Float(string="التغطية بالنسبة المئوية", compute='_compute_percentage_amount', digits=(3,2))
    coverage_in_words = fields.Char(string="كتابة")
    bank_account_code = fields.Char(string="حساب البنك الخاص بالكود")
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)

    is_full_coverage = fields.Boolean(string="التغطية بالكامل", tracking=True, copy=False)
    is_reversal = fields.Boolean(string="الرد", tracking=True)

    # حسابات محاسبية
    coverage_account_id = fields.Many2one('account.account', string="حساب تغطية خطاب الضمان", required=True, default=_default_coverage_account)
    bank_account_id = fields.Many2one('account.account', string="حساب البنك", required=True)
    guarantee_account_id = fields.Many2one('account.account', string="حساب خطاب الضمان", required=True, default=_default_guarantee_account)

    journal_id = fields.Many2one('account.journal', string="اليومية", required=True)

    move_ids = fields.One2many('account.move', 'bank_guarantee_id', string="القيود")
    move_count = fields.Integer(compute='_compute_move_count')

    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('reversed', 'Reversed'),
    ], default='draft', tracking=True)
    guarantee_type = fields.Selection([
        ('primary', 'ابتدائي'),
        ('final', 'نهائي')
    ], default='', required=1)
    child_ids = fields.One2many(
        'bank.guarantee',
        'parent_id',
        string="Extensions"
    )

    child_count = fields.Integer(
        compute='_compute_child_count'
    )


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
                    super(BankGuarantee, move).write({
                        'analytic_distribution': {
                            str(move.analytic_account_id.id): 100.0
                        }
                    })
                else:
                    super(BankGuarantee, move).write({
                        'analytic_distribution': False
                    })

            elif 'analytic_distribution' in vals:
                distribution = move.analytic_distribution or {}
                if distribution and len(distribution) == 1:
                    analytic_id = int(list(distribution.keys())[0])
                    if move.analytic_account_id.id != analytic_id:
                        super(BankGuarantee, move).write({
                            'analytic_account_id': analytic_id
                        })
                else:
                    if move.analytic_account_id:
                        super(BankGuarantee, move).write({
                            'analytic_account_id': False
                        })

        return res


    @api.depends('amount','coverage_amount')
    def _compute_percentage_amount(self):
        for rec in self:
            rec.percentage_amount = 0
            if rec.coverage_amount and rec.amount:
                rec.percentage_amount = 100 * rec.coverage_amount / rec.amount

    @api.model
    def create(self, vals):
        for v in vals:
            if v.get('ref', 'New') == 'New':
                v['ref'] = self.env['ir.sequence'].next_by_code('bank.guarantee')
        return super().create(vals)

    def _compute_child_count(self):
        for rec in self:
            rec.child_count = len(rec.child_ids)

    def action_view_children(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Extensions',
            'res_model': 'bank.guarantee',
            'view_mode': 'list,form',
            'domain': [('parent_id', '=', self.id)],
            'context': {
                'default_parent_id': self.id
            }
        }

    def action_view_parent(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Original Guarantee',
            'res_model': 'bank.guarantee',
            'view_mode': 'form',
            'res_id': self.parent_id.id,
        }

    def action_extend(self):
        self.ensure_one()

        new_rec = self.create({
            'parent_id': self.id,
            'is_extension': True,

            # 👇 انسخ البيانات المهمة
            'name': 'CMP/' + self.name,
            'partner_id': self.partner_id.id,
            'amount': self.amount,
            'coverage_amount': self.coverage_amount,
            'journal_id': self.journal_id.id,
            'bank_account_id': self.bank_account_id.id,
            'guarantee_account_id': self.guarantee_account_id.id,
            'coverage_account_id': self.coverage_account_id.id,
            'guarantee_type': self.guarantee_type,
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': new_rec.id,
            'view_mode': 'form',
            'target': 'current',
        }

    @api.depends('move_ids')
    def _compute_move_count(self):
        for rec in self:
            rec.move_count = len(rec.move_ids)

    @api.onchange('contract_management_id')
    def _onchange_contract_management_id(self):
        if self.contract_management_id:
            self.partner_id = self.contract_management_id.partner_id
        else:
            self.partner_id = False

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

    @api.constrains('is_full_coverage')
    def _check_full_coverage(self):
        for rec in self:
            moves = []
            if rec.is_full_coverage and rec.amount:
                if rec.state != 'confirmed':
                    raise ValidationError(_("لابد أن يكون القيد مؤكد أولاً."))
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
            elif not rec.is_full_coverage:
                for move in rec.move_ids.filtered(lambda m: m.state == 'posted'):
                    move.button_draft()
                    move.button_cancel()
                    move.unlink()

    @api.constrains('is_reversal')
    def action_reversal(self):
        for rec in self:
            if rec.is_reversal:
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

                rec.state = 'reversed'
            else:
                reversed_moves = self.env['account.move'].search([
                    ('reversed_entry_id', 'in', rec.move_ids.ids)
                ])

                for move in reversed_moves:
                    if move.state == 'posted':
                        move.button_draft()
                    move.button_cancel()
                    move.unlink()

                rec.state = 'draft'

    def action_view_moves(self):
        return {
            'name': _("القيود المحاسبية"),
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('bank_guarantee_id', '=', self.id)],
        }
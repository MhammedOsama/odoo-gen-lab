from odoo import models, fields, api, _
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = "account.move"

    upload = fields.Boolean()
    upload_date = fields.Date()
    inspection = fields.Boolean()
    inspection_date = fields.Date()
    review = fields.Boolean()
    review_date = fields.Date()
    payment_link = fields.Boolean()
    payment_date = fields.Date()
    cashing = fields.Boolean()
    cashing_date = fields.Date()

    sales_approved = fields.Boolean(string="Sales Approved", copy=False)
    sales_approved_by = fields.Many2one('res.users', string="Sales Approved By", copy=False)
    sales_approved_date = fields.Datetime(string="Sales Approved Date", copy=False)

    accountant_approved = fields.Boolean(string="Accountant Approved", copy=False)
    accountant_approved_by = fields.Many2one('res.users', string="Accountant Approved By", copy=False)
    accountant_approved_date = fields.Datetime(string="Accountant Approved Date", copy=False)

    approval_state = fields.Selection([
        ('draft', 'Draft'),
        ('sales', 'Sales Approved'),
        ('accountant', 'Accountant Approved'),
    ], string="Approval State", compute="_compute_approval_state", store=True)

    @api.depends('sales_approved', 'accountant_approved')
    def _compute_approval_state(self):
        for rec in self:
            if rec.accountant_approved:
                rec.approval_state = 'accountant'
            elif rec.sales_approved:
                rec.approval_state = 'sales'
            else:
                rec.approval_state = 'draft'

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
        for rec in self:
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
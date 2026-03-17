from odoo import models, _, fields
from odoo.exceptions import ValidationError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    ACCOUNTANT_EMAIL = "mohamed.accountant@company.com"

    def _get_or_create_manual_lot(self, move):
        self.ensure_one()
        StockLot = self.env['stock.lot']

        lot_name = (move.manual_lot_name or '').strip()
        if not lot_name:
            return False

        lot = StockLot.search([
            ('name', '=', lot_name),
            ('product_id', '=', move.product_id.id),
            ('company_id', '=', self.company_id.id),
        ], limit=1)

        if not lot:
            lot = StockLot.create({
                'name': lot_name,
                'product_id': move.product_id.id,
                'company_id': self.company_id.id,
            })

        if move.manual_expiry_date:
            lot.expiration_date = move.manual_expiry_date

        return lot

    def _apply_manual_lot_on_move_lines(self):
        for picking in self:
            for move in picking.move_ids:
                if not move.product_id or not move.manual_lot_name:
                    continue

                # اشتغل فقط على المنتجات اللي عليها تتبع باللوت أو السيريال
                if move.product_id.tracking not in ('lot', 'serial'):
                    continue

                lot = picking._get_or_create_manual_lot(move)
                if not lot:
                    continue

                # كل line = lot واحد
                target_mls = move.move_line_ids.filtered(
                    lambda ml: not ml.lot_id and not ml.lot_name
                )

                qty_to_set = move.product_uom_qty or 0.0

                if target_mls:
                    ml = target_mls[0]
                    ml.lot_id = lot.id
                    ml.qty_done = qty_to_set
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

    def button_validate(self):
        for picking in self:
            print("PICKING:", picking.name)
            print("STATE BEFORE SUPER:", picking.state)
            print("SOURCE:", picking.location_id.display_name, picking.location_id.usage)
            print("DEST:", picking.location_dest_id.display_name, picking.location_dest_id.usage)
            for move in picking.move_ids:
                if move.product_id and move.product_id.tracking in ('lot', 'serial'):
                    if not move.manual_lot_name:
                        raise ValidationError(_(
                            "Please set Lot for product: %s"
                        ) % move.product_id.display_name)

            picking._apply_manual_lot_on_move_lines()

        res = super().button_validate()

        done_returns = self.filtered(lambda p: p.state == 'done' and p._is_customer_return())
        if done_returns:
            done_returns._notify_specific_accountant_inbox()
            done_returns._create_accountant_activity()

        return res
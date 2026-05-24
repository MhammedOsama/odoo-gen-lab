{
    'name': 'Stock Product Edits',
    'summary': 'Stock Product Edits',
    'author': "Ezzeldin Mohamed",
    'version': '19.1',
    'license': 'AGPL-3',
    'sequence': 1,
    'depends': [
        'base','stock', 'product', 'purchase', 'product_expiry', 'contacts'
    ],
    'data': [
        # 'security/ir.model.access.csv',
        # 'report/',
        # 'wizard/',
        'data/cron.xml',
        'views/stock_lot.xml',
        'views/purchase_order.xml',
        # 'views/product_view.xml',
        'views/stock_picking.xml',
        'views/res_config_settings.xml',
        # 'data/',
    ],
    'demo': [
        # 'demo/',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}

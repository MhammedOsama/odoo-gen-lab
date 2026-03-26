{
    'name': 'Account Management',
    'summary': 'Account Management',
    'author': "Mohamed Osama",
    'version': '19.1',
    'license': 'AGPL-3',
    'sequence': 1,
    'depends': [
        'base',
        "account",
        "accountant",
        "hr",
    ],
    'data': [
        "security/ir.model.access.csv",
        'data/review_pitch_sequence.xml',
        "views/account_move_views.xml",
        'views/account_payment_register_views.xml',
        'views/review_pitch_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}

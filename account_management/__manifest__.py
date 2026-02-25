{
    'name': 'Account_management',
    'summary': 'Account_management',
    'author': "Mohamed Osama",
    'version': '19.1',
    'license': 'AGPL-3',
    'sequence': 1,
    'depends': [
        'base',
        "account"
    ],
    'data': [
        "security/ir.model.access.csv",
        "views/account_move_views.xml",
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}

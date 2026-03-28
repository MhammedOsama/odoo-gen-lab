{
    'name': 'Bank Guarantee',
    'summary': 'Bank Guarantee',
    'author': "Bank Guarantee",
    'version': '19.1',
    'license': 'AGPL-3',
    'sequence': 1,
    'category': "Accounting",
    'depends': [
        'base',
        "account",
        "accountant",
        "sale_management",
    ],
    'data': [
        "security/ir.model.access.csv",
        'views/bank_guarantee_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}

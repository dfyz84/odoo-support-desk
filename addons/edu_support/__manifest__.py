{
    'name': 'Educational Support Desk',
    'version': '19.0.1.0.0',
    'summary': 'Support tickets, categories, assignment and SLA control',
    'description': 'Учебный модуль службы технической поддержки: обращения, категории, '
                   'исполнители и контроль сроков решения.',
    'author': 'Ivan Petrenko',
    'category': 'Services',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [
        'security/support_security.xml',
        'security/ir.model.access.csv',
        'data/support_data.xml',
        'views/category_views.xml',
        'views/ticket_views.xml',
        'views/support_menus.xml',
    ],
    'application': True,
    'installable': True,
    'auto_install': False,
}

from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'fin_accounts': 'fin-accounts-api-list',
    'fin_journals': 'fin-journals-api-list',
    'fin_bills': 'fin-bills-api-list',
    'fin_report_trial': 'fin-report-trial-api-list',
    'fin_report_income': 'fin-report-income-api-list',
    'fin_report_balance': 'fin-report-balance-api-list',
    'fin_report_ledger': 'fin-report-ledger-api-list',
})

_GROUP = {'module_key': 'finance', 'group': 'Finance', 'group_icon': 'wallet', 'group_order': 120}

register_nav(NavItem(key='fin-journals', extra_paths=('/finance/journal-form/',), label='Journal entries', url_name='fin-journals-list', icon='list',
                     permission='finance.journal.view', section='Books', order=10, **_GROUP))
register_nav(NavItem(key='fin-accounts', label='Chart of accounts', url_name='fin-accounts-list', icon='layers',
                     permission='finance.account.view', section='Books', order=20, **_GROUP))
register_nav(NavItem(key='fin-bills', extra_paths=('/finance/bill-form/',), label='Bills and expenses', url_name='fin-bills-list', icon='file-text',
                     permission='finance.bill.view', section='Payables', order=30, **_GROUP))
register_nav(NavItem(key='fin-report-income', label='Profit and loss', url_name='fin-report-income-list', icon='wallet',
                     permission='finance.report.view', section='Reports', order=40, **_GROUP))
register_nav(NavItem(key='fin-report-balance', label='Balance sheet', url_name='fin-report-balance-list', icon='layout',
                     permission='finance.report.view', section='Reports', order=50, **_GROUP))
register_nav(NavItem(key='fin-report-trial', label='Trial balance', url_name='fin-report-trial-list', icon='list',
                     permission='finance.report.view', section='Reports', order=60, **_GROUP))
register_nav(NavItem(key='fin-report-ledger', label='General ledger', url_name='fin-report-ledger-list', icon='file-text',
                     permission='finance.report.view', section='Reports', order=70, **_GROUP))

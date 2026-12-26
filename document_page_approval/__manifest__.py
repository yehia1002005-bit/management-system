# Copyright (C) 2013 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'اعتماد الوثائق',
    "version": '19.0.1.0.3',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Knowledge Management",
    "depends": ["document_page", "mail"],
    "data": [
        "data/email_template.xml",
        "views/document_page_approval.xml",
        "security/document_page_security.xml",
    ],
    "images": [
        "images/category.png",
        "images/page_history_list.png",
        "images/page_history.png",
    ],
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    'description': 'ضبط مراجعة الوثائق واعتمادها ومتابعة سجل الإصدارات.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'ضبط مراجعة الوثائق واعتمادها ومتابعة سجل الإصدارات.',
}

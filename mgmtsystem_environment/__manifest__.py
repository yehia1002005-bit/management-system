# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'الإدارة البيئية',
    "summary": 'تنظيم عمليات نظام الإدارة البيئية ووثائقه ومتابعة الجوانب ذات الصلة.',
    "version": '19.0.1.0.4',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": [
        "mgmtsystem_manual",
        "mgmtsystem_audit",
        "document_page_environment_manual",
        "document_page_environmental_aspect",
        "mgmtsystem_review",
    ],
    "data": ["data/environment.xml"],
    "installable": True,
    "application": True,
    
    'description': 'تنظيم عمليات نظام الإدارة البيئية ووثائقه ومتابعة الجوانب ذات الصلة.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
}

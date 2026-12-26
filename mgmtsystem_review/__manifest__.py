# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'المراجعة الإدارية',
    "version": '19.0.1.2.5',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management System",
    "depends": ["mgmtsystem_nonconformity"],
    "data": [
        "security/ir.model.access.csv",
        "security/mgmtsystem_review_security.xml",
        "data/ir_sequence.xml",
        "views/mgmtsystem_review.xml",
        "views/res_users.xml",
        "report/review.xml",
        "report/report.xml",
    ],
    "installable": True,
    'description': 'تنظيم اجتماعات المراجعة الإدارية ومخرجاتها وقراراتها ومتابعتها.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'تنظيم اجتماعات المراجعة الإدارية ومخرجاتها وقراراتها ومتابعتها.',
}

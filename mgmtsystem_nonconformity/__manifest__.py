# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": 'عدم المطابقة',
    "version": '19.0.1.2.3',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": ["mgmtsystem_action", "document_page_procedure"],
    "data": [
        "security/ir.model.access.csv",
        "security/mgmtsystem_nonconformity_security.xml",
        "views/mgmtsystem_nonconformity.xml",
        "views/mgmtsystem_origin.xml",
        "views/mgmtsystem_cause.xml",
        "views/mgmtsystem_severity.xml",
        "views/mgmtsystem_action.xml",
        "views/mgmtsystem_nonconformity_stage.xml",
        "data/sequence.xml",
        "data/mgmtsystem_nonconformity_severity.xml",
        "data/mgmtsystem_nonconformity_origin.xml",
        "data/mgmtsystem_nonconformity_cause.xml",
        "data/mgmtsystem_nonconformity_stage.xml",
        "data/mail_message_subtype.xml",
        "reports/mgmtsystem_nonconformity_report.xml",
    ],
    "demo": [
        "demo/mgmtsystem_nonconformity_origin.xml",
        "demo/mgmtsystem_nonconformity_cause.xml",
        "demo/mgmtsystem_nonconformity.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "mgmtsystem_nonconformity/static/src/**/*.xml",
            "mgmtsystem_nonconformity/static/src/**/*.esm.js",
        ],
        "web.assets_unit_tests": [
            "mgmtsystem_nonconformity/static/tests/**/*",
        ],
    },
    "installable": True,
    'description': 'تسجيل حالات عدم المطابقة وتحليل أسبابها ومتابعة إجراءات المعالجة والتحقق.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'تسجيل حالات عدم المطابقة وتحليل أسبابها ومتابعة إجراءات المعالجة والتحقق.',
}

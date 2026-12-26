# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'الإجراءات والتحسين',
    "version": '19.0.1.0.5',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": ["mgmtsystem", "mail"],
    "data": [
        "data/mgmtsystem_action_stage.xml",
        "data/automated_reminder.xml",
        "data/email_template.xml",
        "security/ir.model.access.csv",
        "security/mgmtsystem_action_security.xml",
        "data/action_sequence.xml",
        "views/mgmtsystem_action.xml",
        "views/mgmtsystem_action_stage.xml",
        "views/mgmtsystem_action_tag.xml",
        "reports/mgmtsystem_action_report.xml",
        "views/menus.xml",
    ],
    "demo": ["demo/mgmtsystem_action.xml"],
    "installable": True,
    'description': 'إدارة الإجراءات الفورية والتصحيحية والوقائية وفرص التحسين ومتابعتها.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'إدارة الإجراءات الفورية والتصحيحية والوقائية وفرص التحسين ومتابعتها.',
}

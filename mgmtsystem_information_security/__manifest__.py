# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'أمن المعلومات',
    "summary": 'تنظيم أنظمة إدارة أمن المعلومات ومتابعة متطلباتها ووثائقها.',
    "version": '19.0.1.0.4',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": [
        "mgmtsystem_manual",
        "mgmtsystem_info_security_manual",
        "mgmtsystem_security_event",
        "mgmtsystem_action",
        "mgmtsystem_audit",
        "mgmtsystem_review",
    ],
    "data": [
        "data/mgmtsystem_system.xml",
        "views/mgmtsystem_action.xml",
    ],
    "installable": True,
    "application": True,
    
    'description': 'تنظيم أنظمة إدارة أمن المعلومات ومتابعة متطلباتها ووثائقها.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
}

# Copyright (C) 2025 Gray Matter Logic (<https://www.graymatterlogic.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'إدارة المخاطر',
    "summary": 'تقييم المخاطر باستخدام احتمالية الحدوث وشدة الأثر.',
    "version": '19.0.1.0.4',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": [
        "mgmtsystem",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/menus.xml",
        "views/mgmtsystem_risk_probability.xml",
        "views/mgmtsystem_risk_severity.xml",
    ],
    "demo": [
        "demo/mgmtsystem_risk_probability.xml",
        "demo/mgmtsystem_risk_severity.xml",
    ],
    "installable": True,
    'description': 'تقييم المخاطر باستخدام احتمالية الحدوث وشدة الأثر.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
}

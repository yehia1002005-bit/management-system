# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'أنظمة الإدارة',
    "version": '19.0.1.2.4',
    "summary": 'تهيئة أنظمة الإدارة المؤسسية وربط عملياتها ووثائقها ضمن بنية موحدة.',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": ["base"],
    "data": [
        "security/mgmtsystem_security.xml",
        "security/ir.model.access.csv",
        "views/menus.xml",
        "views/mgmtsystem_system.xml",
        "views/res_config.xml",
    ],
    "application": True,
    'description': 'تهيئة أنظمة الإدارة المؤسسية وربط عملياتها ووثائقها ضمن بنية موحدة.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
}

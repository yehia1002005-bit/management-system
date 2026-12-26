# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": 'تقييم مخاطر الأخطار',
    "version": '19.0.2.0.4',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": ["mgmtsystem_hazard", "mgmtsystem_risk", "hr"],
    "data": [
        "security/ir.model.access.csv",
        "security/mgmtsystem_hazard_security.xml",
        "data/mgmtsystem_hazard_risk_computation.xml",
        "data/mgmtsystem_hazard_risk_type.xml",
        "views/mgmtsystem_hazard.xml",
        "views/mgmtsystem_hazard_risk_type.xml",
        "views/mgmtsystem_hazard_risk_computation.xml",
        "views/mgmtsystem_hazard_residual_risk.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    'description': 'ربط الأخطار بتقييم المخاطر ومتابعة الضوابط ذات الصلة.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'ربط الأخطار بتقييم المخاطر ومتابعة الضوابط ذات الصلة.',
}

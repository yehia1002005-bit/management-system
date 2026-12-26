# Copyright (C) 2015 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'الأحداث الأمنية المحتملة',
    "version": '19.0.2.0.3',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "development_status": "Beta",
    
    "depends": [
        "mgmtsystem",
        "document_page",
        "mgmtsystem_risk",
    ],
    "data": [
        "data/document_page.xml",
        "data/mgmtsystem_risk_matrix_level.xml",
        "security/ir.model.access.csv",
        "views/menus.xml",
        "views/mgmtsystem_security_asset_category.xml",
        "views/mgmtsystem_security_asset_primary.xml",
        "views/mgmtsystem_security_asset_supporting.xml",
        "views/mgmtsystem_security_event.xml",
        "views/mgmtsystem_security_event_control.xml",
        "views/mgmtsystem_security_event_scenario.xml",
        "views/mgmtsystem_security_control.xml",
        "views/mgmtsystem_security_threat_source.xml",
        "views/mgmtsystem_security_vector.xml",
        "views/mgmtsystem_risk_matrix.xml",
        "views/mgmtsystem_risk_matrix_level.xml",
        "report/report.xml",
        "report/report_risk_matrix.xml",
    ],
    "demo": ["demo/mgmtsystem_security_event.xml"],
    "installable": True,
    'description': 'توثيق الأحداث الأمنية المحتملة وتحليل سيناريوهاتها ومخاطرها.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'توثيق الأحداث الأمنية المحتملة وتحليل سيناريوهاتها ومخاطرها.',
}

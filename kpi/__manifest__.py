# Copyright 2012 - Now Savoir-faire Linux <https://www.savoirfairelinux.com/>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": 'مؤشرات الأداء الرئيسية',
    "version": '19.0.1.0.4',
    "author": 'Yahya alnajjar',
    "website": '',
    "license": "AGPL-3",
    "category": "Report",
    "depends": ["base_external_dbsource", "spreadsheet_dashboard"],
    "data": [
        "security/kpi_security.xml",
        "security/ir.model.access.csv",
        "views/kpi_category_views.xml",
        "views/kpi_history_views.xml",
        "views/kpi_threshold_range_views.xml",
        "views/kpi_threshold_views.xml",
        "views/kpi_views.xml",
        "views/menu.xml",
        "data/ir_cron.xml",
    ],
    "demo": [
        "demo/kpi_demo.xml",
    ],
    "images": [
        "images/kpi_definition.png",
        "images/kpi_computation.png",
        "images/kpi_threshold.png",
        "images/kpi_range.png",
    ],
    "development_status": "Beta",
    
    'maintainer': 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    'description': 'تعريف مؤشرات الأداء وإدارة مصادرها ومتابعة نتائج القياس.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'تعريف مؤشرات الأداء وإدارة مصادرها ومتابعة نتائج القياس.',
}

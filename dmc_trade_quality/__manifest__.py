{
    "name": "إدارة الجودة والأداء والتدقيق المؤسسي",
    "summary": "إدارة الجودة والأداء والرقابة والتدقيق المبني على المخاطر",
    "version": "19.0.1.2.0",
    "author": "Yahya alnajjar",
    "maintainer": "Yahya alnajjar <y.alnajjar@outlook.sa>",
    "category": "Management Systems",
    "license": "AGPL-3",
    "depends": ["mgmtsystem_nonconformity", "mgmtsystem_audit", "mgmtsystem_quality", "purchase_stock", "sale_stock", "stock", "mail", "hr", "hr_attendance", "hr_holidays", "fleet", "account"],
    "data": ["security/ir.model.access.csv", "security/quality_rules.xml", "security/kpi_evidence_rules.xml", "security/audit_rules.xml", "data/quality_data.xml", "views/quality_views.xml", "data/performance_data.xml", "views/performance_views.xml", "data/kpi_advanced_data.xml", "views/kpi_evidence_views.xml", "data/audit_catalog.xml", "views/audit_views.xml", "report/audit_report.xml"],
    "installable": True,
    "application": False,
}

{
    "name": "إدارة الجودة والأداء والتدقيق المؤسسي",
    "summary": "إدارة الجودة والأداء والرقابة والتدقيق المبني على المخاطر",
    "version": "19.0.1.9.2",
    "author": "Yahya alnajjar",
    "maintainer": "Yahya alnajjar <y.alnajjar@outlook.sa>",
    "category": "Management Systems",
    "license": "AGPL-3",
    "depends": ["mgmtsystem_nonconformity", "mgmtsystem_audit", "mgmtsystem_quality", "mgmtsystem_review", "purchase_stock", "sale_stock", "stock", "mail", "hr", "hr_attendance", "hr_holidays", "fleet", "account"],
    "data": ["security/ir.model.access.csv", "security/quality_rules.xml", "security/kpi_evidence_rules.xml", "security/audit_rules.xml", "security/financial_audit_rules.xml", "data/quality_data.xml", "views/quality_views.xml", "data/performance_data.xml", "views/performance_views.xml", "data/kpi_advanced_data.xml", "views/kpi_evidence_views.xml", "data/audit_catalog.xml", "views/audit_views.xml", "report/audit_report.xml", "views/sector_settings.xml", "data/analysis_sequence.xml", "data/financial_control_catalog.xml", "views/governance_views.xml", "views/financial_audit_views.xml", "data/grc_kpi_data.xml", "views/management_review_views.xml", "security/financial_close_rules.xml", "views/financial_close_views.xml", "security/native_kpi_rules.xml", "views/native_kpi_views.xml", "views/audit_planning_views.xml", "security/followup_rules.xml", "views/followup_views.xml", "views/kpi_trend_views.xml", "views/warehouse_dashboard_views.xml", "data/sector_analysis_catalog.xml"],
    "installable": True,
    "application": False,
}

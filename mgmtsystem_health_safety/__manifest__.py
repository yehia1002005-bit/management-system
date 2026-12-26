# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": "Health and Safety Management System",
    "summary": "Manage your health and safety management system",
    "version": '19.0.1.0.3',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": [
        "mgmtsystem_manual",
        "mgmtsystem_audit",
        "document_page_health_safety_manual",
        "mgmtsystem_review",
        "mgmtsystem_hazard_risk",
    ],
    "data": ["data/health_safety.xml"],
    "installable": True,
    "application": True,
    
    'description': 'تنظيم نظام إدارة الصحة والسلامة المهنية ووثائقه وعملياته.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
}

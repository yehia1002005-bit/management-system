# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": 'التدقيق',
    "version": '19.0.1.0.5',
    "author": 'Yahya alnajjar',
    "maintainer": 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    "website": '',
    "license": "AGPL-3",
    "category": "Management Systems",
    "depends": ["mgmtsystem_nonconformity", "base_automation"],
    "data": [
        "security/ir.model.access.csv",
        "security/mgmtsystem_audit_security.xml",
        "data/audit_sequence.xml",
        "data/audit_automated_actions.xml",
        "views/mgmtsystem_audit.xml",
        "views/res_users.xml",
        "report/audit.xml",
        "report/verification.xml",
        "report/report.xml",
        "report/mgmtsystem_audit_pivot.xml",
        "wizard/copy_verification_lines.xml",
    ],
    "demo": ["demo/demo_audit.xml"],
    'description': 'تنظيم مهام التدقيق وقوائم التحقق وتوثيق نتائج الفحص.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'تنظيم مهام التدقيق وقوائم التحقق وتوثيق نتائج الفحص.',
}

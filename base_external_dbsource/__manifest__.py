# Copyright <2011> <Daniel Reis, Maxime Chambreuil, Savoir-faire Linux>
# Copyright <2016> <Henry Zhou MAXodoo>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": 'مصادر قواعد البيانات الخارجية',
    "version": '19.0.1.0.3',
    "category": "Tools",
    "author": 'Yahya alnajjar',
    "website": '',
    "license": "LGPL-3",
    "images": ["images/screenshot01.png"],
    "depends": ["base"],
    "data": [
        "views/base_external_dbsource.xml",
        "security/ir.model.access.csv",
        "security/base_external_dbsource_security.xml",
    ],
    "demo": ["demo/base_external_dbsource.xml"],
    "installable": True,
    'maintainer': 'Yahya alnajjar <y.alnajjar@outlook.sa>',
    'description': 'تهيئة اتصالات مصادر البيانات الخارجية واستخدامها في عمليات التكامل المصرح بها.\n\nالتطوير والدعم الفني: Yahya alnajjar\ny.alnajjar@outlook.sa',
    'summary': 'تهيئة اتصالات مصادر البيانات الخارجية واستخدامها في عمليات التكامل المصرح بها.',
}

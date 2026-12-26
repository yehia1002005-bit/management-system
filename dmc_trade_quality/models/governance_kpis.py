# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.


def governance_metric_spec(engine, code):
    """Read only the authorised native GRC register; no inferred compliance."""
    c = engine.company()
    reviews = c + [('review_id.dmc_managed', '=', True)]
    approved_reviews = reviews + [('review_id.dmc_stage', '=', 'issued')] + engine.dates('review_id.dmc_approved_at', True)
    treatments = c + [('risk_id.state', '=', 'approved')]
    checks = c + [('state', '=', 'approved')] + engine.dates('check_date')
    kri = c + [('state', '=', 'approved')] + engine.dates('reading_date')
    tests = c + [('state', '=', 'approved')] + engine.dates('test_date')
    incidents = c + [('state', '=', 'approved')] + engine.dates('incident_date')
    specs = {
        'GRC18': ('dmc.review.process.coverage', reviews + [('review_id.dmc_stage','in',['draft','review'])],
                  [('status', '=', 'pending')], False),
        'GRC19': ('dmc.review.process.coverage', approved_reviews + [('status','not in',['pending','na'])],
                  [('status', '=', 'data_gap')], True),
        'GRC20': ('dmc.erm.treatment', treatments,
                  [('date_due', '<', engine.today), ('state','!=','approved')], False),
        'GRC21': ('dmc.erm.compliance.check', checks, [('result','in',['partial','noncompliant'])], True),
        'GRC22': ('dmc.erm.kri.reading', kri, [('result','=','critical')], False),
        'GRC23': ('dmc.erm.continuity.test', tests, [('result','=','fail')], True),
    }
    for code_id, category in (('GRC24','safety'), ('GRC25','environment'), ('GRC26','technology'), ('GRC27','people')):
        specs[code_id] = ('dmc.erm.incident', incidents+[('category','=',category)],
                          [('incident_type','in',['incident','loss'])], False)
    return specs.get(code)

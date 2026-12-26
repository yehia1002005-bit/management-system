# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
"""HR metrics on native Odoo 19 records or explicitly approved period evidence.

Definitions distinguish operational signals from audit conclusions. No employee
wage, bank, identity, private medical or attendance location fields are read.
"""
from datetime import timedelta

HR_ATTENDANCE = 'hr_attendance.group_hr_attendance_manager'
HR_LEAVE = 'hr_holidays.group_hr_holidays_manager'
HR_RECRUITMENT = 'hr_recruitment.group_hr_recruitment_manager'
ACCOUNT = 'account.group_account_manager'
HR_EXTRA_GROUPS = {
    'HR04': (HR_ATTENDANCE, HR_LEAVE),
    'HR13': (HR_LEAVE,),
    **dict.fromkeys(('HR14', 'HR15', 'HR16'), (HR_ATTENDANCE,)),
    **dict.fromkeys(('HR18', 'HR19', 'HR20'), (HR_RECRUITMENT,)),
    **dict.fromkeys(('HR27', 'HR28', 'HR30'), (ACCOUNT,)),
}
# Native automatic measures. Verified-only metrics use the existing evidence flow.
HR_NATIVE_CODES = frozenset('HR%02d' % x for x in range(7, 22))
# Manually supplied component totals require an independently approved source,
# and are explicitly not represented as native payroll/appraisal data.
HR_EVIDENCE_COMPONENTS = {
    'HR22': ('الوظائف المعتمدة المشغولة وفق خطة التوظيف', 'إجمالي الوظائف المعتمدة القابلة للإشغال'),
    'HR23': ('التقييمات المنجزة في موعدها من المجتمع المستحق', 'إجمالي تقييمات الأداء المستحقة في الفترة'),
    'HR24': ('متطلبات التدريب الإلزامي المنجزة في موعدها', 'إجمالي متطلبات التدريب المستحقة في الفترة'),
    'HR25': ('إجمالي ساعات التدريب الرسمي الموثقة في الفترة', 'متوسط مكافئ الدوام الكامل للفترة FTE'),
    'HR26': ('الوظائف الحرجة المشمولة ببديل جاهز معتمد', 'إجمالي الوظائف الحرجة المعتمدة'),
    'HR27': ('إجمالي تكلفة القوى العاملة المطابقة للأستاذ العام بعملة الشركة', 'متوسط مكافئ الدوام الكامل للفترة FTE'),
    'HR28': ('بنود كشف الرواتب المختبرة ذات فروق غير محلولة', 'إجمالي بنود الرواتب المختبرة'),
    'HR29': ('عدد المستجيبين الفريدين ذوي التقييم الإيجابي حسب السياسة', 'جميع المستجيبين الفريدين ذوي الإجابة الصالحة'),
    'HR30': ('إجمالي إيراد المبيعات الدفتري المعتمد بعملة الشركة', 'متوسط مكافئ الدوام الكامل للفترة FTE'),
    'HR31': ('مجموعات الوظائف التي استكملت مراجعة سياسة الأجور المعتمدة', 'إجمالي مجموعات الوظائف المشمولة بالخطة المستحقة'),
    'HR32': ('ملفات الموظفين التي استوفت الضوابط القانونية المحددة والمعتمدة', 'ملفات الموظفين المشمولة بنطاق الفحص'),
}
HR_EVIDENCE_PERCENTAGES = set(HR_EVIDENCE_COMPONENTS) - {'HR25', 'HR27', 'HR30'}


def hr_metric_spec(engine, code):
    """Return exact model, observed population, numerator filter and kind.
    All domains explicitly scope source company; archived sources are queried
    when they are relevant, not hidden by ORM's default active filter.
    """
    company = engine.company()
    today = engine.today
    employees = company + [('active', '=', True)]
    # Stable, persisted current_version_id avoids caller context's version_id
    # switching a metric to a historical employee record.
    employees_under_contract = employees + [
        ('current_version_id.employee_type', 'in', ['employee', 'worker'])]
    end_field = 'current_version_id.contract_date_end'
    start_field = 'current_version_id.contract_date_start'
    attendance = [('employee_id.company_id', '=', engine.c),
                  ('check_out', '!=', False)] + engine.dates('date')
    leave = company + [('state', 'in', ['confirm', 'validate1', 'validate', 'refuse']),
                       ('request_date_from', '!=', False),
                       ('request_date_from', '<', today)]
    overtime_30 = [('employee_id.company_id', '=', engine.c), ('check_out', '!=', False),
                   ('date', '>=', today - timedelta(days=29)), ('date', '<=', today),
                   ('overtime_hours', '>', 0)]
    specs = {
        'HR07': ('hr.employee', employees_under_contract,
                 [(start_field, '<=', today), (start_field, '!=', False),
                  '|', (end_field, '=', False), (end_field, '>=', today)], 'ratio'),
        'HR08': ('hr.employee', employees_under_contract,
                 [(end_field, '!=', False), (end_field, '<', today)], 'count'),
        'HR09': ('hr.employee', employees_under_contract,
                 [(start_field, '!=', False), (start_field, '<=', today),
                  (end_field, '>=', today), (end_field, '<=', today + timedelta(days=30))], 'count'),
        'HR10': ('hr.employee', employees, [('current_version_id.department_id', '=', False)], 'count'),
        'HR11': ('hr.employee', employees, [('current_version_id.job_id', '=', False)], 'count'),
        # Only recorded permit dates are eligible, and include expiry alert.
        'HR12': ('hr.employee', employees + [('work_permit_expiration_date', '!=', False)],
                 [('work_permit_expiration_date', '<=', today + timedelta(days=30))], 'count'),
        'HR13': ('hr.leave', leave, [('state', 'in', ['confirm', 'validate1'])], 'count'),
        'HR14': ('hr.attendance', attendance,
                 ['|', ('in_mode', '=', 'manual'), ('out_mode', '=', 'manual')], 'ratio'),
        'HR15': ('hr.attendance', overtime_30, [('overtime_status', '=', 'to_approve')], 'count'),
        'HR16': ('hr.attendance', attendance,
                 [('overtime_status', '=', 'approved'), ('validated_overtime_hours', '>', 0)],
                 'sum_overtime'),
        'HR17': ('hr.version', company + [('active', '=', True), ('employee_id', '!=', False),
                                          ('contract_date_start', '!=', False), ('contract_date_start','<=',today)],
                 engine.dates('contract_date_start'), 'episodes'),
        'HR18': ('hr.job', company + [('active', '=', True)], [], 'sum_recruitment'),
        'HR19': ('hr.applicant', company + [('job_id', '!=', False)] + engine.dates('create_date', True),
                 [], 'count'),
        'HR20': ('hr.applicant', company + [('job_id', '!=', False),
                                            ('stage_id.hired_stage', '=', True),
                                            ('refuse_reason_id', '=', False),
                                            ('date_closed', '!=', False)] +
                  engine.dates('date_closed', True), [], 'hire_days'),
        'HR21': ('hr.resume.line', [('employee_id.company_id', '=', engine.c),
                                    ('line_type_id.is_course', '=', True), ('date_end', '!=', False),
                                    ('date_end', '<=', today)] + engine.dates('date_end'),
                 [], 'training_people'),
    }
    return specs.get(code)


def hr_source(engine, code):
    """Check optional app and source ACLs before any ORM read."""
    from .performance import SourceUnavailable
    spec = hr_metric_spec(engine, code)
    if not spec:
        return None
    name, base, matched, kind = spec
    if code in ('HR18', 'HR19', 'HR20') and 'hr.applicant' not in engine.env:
        raise SourceUnavailable()
    if name not in engine.env:
        raise SourceUnavailable()
    model = engine.model(name).with_context(active_test=False, version_id=False)
    model.check_access('read')
    return model, base, matched, kind


def compute_hr_metric(engine, code):
    from .performance import SourceUnavailable
    data = hr_source(engine, code)
    model, base, matched, kind = data
    n = model.search_count(base)
    if not n:
        return None
    if kind in ('ratio', 'count'):
        count = model.search_count(base + matched) if matched else n
        if count > n:
            raise SourceUnavailable()
        return (100.0 * count / n if kind == 'ratio' else count, n)
    if kind in ('sum_overtime', 'sum_recruitment'):
        field = 'validated_overtime_hours' if kind == 'sum_overtime' else 'no_of_recruitment'
        amount = model._read_group(base + matched, [], [field + ':sum'])[0][0]
        return amount or 0.0, n
    # Bounded exact population: exceeding the bound blocks, never truncates.
    fields = {'episodes': ['employee_id', 'contract_date_start'],
              'hire_days': ['create_date', 'date_closed'],
              'training_people': ['employee_id']}[kind]
    if n > 10000:
        raise SourceUnavailable()
    rows = model.search_fetch(base, fields, limit=10001)
    if len(rows) != n:
        raise SourceUnavailable()
    if kind == 'episodes':
        episodes = {(r.employee_id.id, r.contract_date_start) for r in rows}
        in_period = {(emp, start) for emp, start in episodes if engine.r.date_from <= start <= engine.r.date_to}
        return len(in_period), len(episodes)
    if kind == 'hire_days':
        if any(not r.create_date or not r.date_closed or r.date_closed < r.create_date for r in rows):
            raise SourceUnavailable()
        return sum((r.date_closed-r.create_date).total_seconds()/86400 for r in rows)/n, n
    return len(set(rows.mapped('employee_id').ids)), n


def hr_source_action(engine, code, population=False):
    """Drill-through shares the same scoped population; interval starts are
    shown as source versions (measurement deduplicates employee/start pairs).
    """
    from .performance import SourceUnavailable
    try:
        data = hr_source(engine, code)
    except SourceUnavailable:
        return False
    if not data:
        return False
    model, base, matched, kind = data
    domain = base if population or kind in ('ratio', 'hire_days', 'training_people', 'sum_recruitment') else base + matched
    return {'type': 'ir.actions.act_window', 'name': 'السجلات الأصلية لمؤشر الموارد البشرية',
            'res_model': model._name, 'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')], 'domain': domain,
            'context': {'active_test': False, 'version_id': False}, 'target': 'current'}

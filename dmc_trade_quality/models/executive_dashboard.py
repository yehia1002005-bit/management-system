# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .performance import AREAS,GROUPS,MetricEngine,WORKSPACES,kpi_group,kpi_has_source_access,workspace_allowed
from .hr_kpi import HR_NATIVE_CODES,hr_metric_spec,hr_source_action

import json

def dashboard_chart_payload(lines):
    """Only aggregate already-materialized review lines; never query sources."""
    total = len(lines)
    populated = empty = blocked = restricted = met = missed = 0
    for line in lines:
        if line.status == 'restricted':
            restricted += 1
        elif line.status in ('measured', 'verified'):
            if line.sample_count > 0:
                populated += 1
                if line.target_set and line.target_status == 'محقق':
                    met += 1
                elif line.target_set and line.target_status == 'دون الهدف':
                    missed += 1
            else:
                empty += 1
        else:
            # Defensive fallback for incomplete or unavailable result statuses.
            blocked += 1
    return {
        'total': total,
        'coverage': {'populated': populated, 'empty': empty,
                     'blocked': blocked, 'restricted': restricted},
        'targets': {'met': met, 'missed': missed,
                    'eligible': met + missed, 'excluded': total - met - missed},
    }


class ExecutiveDashboard(models.TransientModel):
    _inherit='dmc.trade.kpi.review'
    _rec_name='dashboard_title'
    dashboard_chart_data = fields.Char(compute='_compute_dashboard_chart_data', compute_sudo=False,
                                       string='بيانات رسوم مؤشرات الأداء')
    @api.depends('line_ids.status', 'line_ids.sample_count', 'line_ids.target_set', 'line_ids.target_status', 'company_id', 'date_from', 'date_to', 'department_scope', 'calculated_at')
    def _compute_dashboard_chart_data(self):
        for review in self:
            payload = dashboard_chart_payload(review.line_ids)
            payload['operations'] = review._workspace_visuals() if review.department_scope or review.area_filter else []
            payload['cards'] = review._workspace_cards() if review.department_scope else []
            review.dashboard_chart_data = json.dumps(payload, separators=(',', ':'))
    def _workspace_visuals(self):
        """Current caller's ORM only. Each graphic partitions a single stated population."""
        self.ensure_one()
        self._check_workspace()
        scope = self.department_scope
        if not self.calculated_at:
            return []
        if not scope and self.area_filter:
            from .department_charts import department_visuals
            return department_visuals(self)
        if scope not in WORKSPACES:
            return []
        e = MetricEngine(self)
        company = e.company()
        result = []
        def chart(title, basis, model, domain, segments):
            try:
                orm = e.model(model)
                counts = [dict(label=label, count=orm.search_count(domain + extra), tone=tone)
                          for label, tone, extra in segments]
                total = orm.search_count(domain)
                if sum(row['count'] for row in counts) != total:
                    # Concurrent changes or uncategorised states: no misleading plot.
                    result.append({'title': title, 'basis': basis, 'unavailable': True})
                    return
                result.append({'title': title, 'basis': basis, 'total': total, 'segments': counts})
            except AccessError:
                result.append({'title': title, 'basis': basis, 'unavailable': True})
        if scope == 'audit':
            chart('مراحل مهام التدقيق', 'لقطة وقت العرض · المهام المرتبطة بعملية',
                  'mgmtsystem.audit', company + [('dmc_process_id', '!=', False)],
                  [('التخطيط','neutral',[('dmc_stage','=','plan')]), ('العمل الميداني','teal',[('dmc_stage','=','fieldwork')]),
                   ('مراجعة التقرير','amber',[('dmc_stage','=','review')]), ('تقرير صادر','green',[('dmc_stage','=','issued')])])
            chart('أهمية الملاحظات المفتوحة', 'لقطة وقت العرض · ملاحظات التدقيق ذات موعد معالجة',
                  'mgmtsystem.nonconformity', company+[('state','!=','done'),('dmc_audit_due_date','!=',False)],
                  [('حرجة','red',[('dmc_audit_severity','=','critical')]), ('مرتفعة','amber',[('dmc_audit_severity','=','high')]),
                   ('متوسطة','teal',[('dmc_audit_severity','=','medium')]), ('منخفضة','green',[('dmc_audit_severity','=','low')]),
                   ('غير مصنفة','neutral',[('dmc_audit_severity','=',False)])])
        elif scope == 'review':
            chart('حالة محاضر المراجعة الإدارية', 'لقطة وقت العرض · المحاضر المؤسسية',
                  'mgmtsystem.review', company+[('dmc_managed','=',True)],
                  [('إعداد','neutral',[('dmc_stage','=','draft')]),('للاعتماد','amber',[('dmc_stage','=','review')]),
                   ('محضر معتمد','green',[('dmc_stage','=','issued')])])
            chart('متابعة إجراءات القرارات المعتمدة', 'لقطة وقت العرض · قرارات إجراءات المحاضر المعتمدة ذات إجراء مرتبط',
                  'mgmtsystem.review.line', company+[('review_id.dmc_managed','=',True),('review_id.dmc_stage','=','issued'),('dmc_decision_kind','=','action'),('action_id','!=',False)],
                  [('مغلق','green',[('action_id.stage_id.is_ending','=',True)]),
                   ('متأخر','red',[('action_id.stage_id.is_ending','=',False),('action_id.date_deadline','!=',False),('action_id.date_deadline','<',e.today)]),
                   ('لم يحن الموعد','teal',[('action_id.stage_id.is_ending','=',False),('action_id.date_deadline','>=',e.today)]),
                   ('بلا موعد','neutral',[('action_id.stage_id.is_ending','=',False),('action_id.date_deadline','=',False)])])
            chart('تقييم مجالات المراجعات المفتوحة', 'لقطة وقت العرض · المحاضر المفتوحة التي هُيئت مصفوفتها',
                  'dmc.review.process.coverage',company+[('review_id.dmc_stage','in',['draft','review'])],
                  [('غير مقيمة','neutral',[('status','=','pending')]),
                   ('دون قصور يستوجب إجراء','green',[('status','=','satisfactory')]),
                   ('قصور','red',[('status','=','action')]), ('أدلة ناقصة','amber',[('status','=','data_gap')]),
                   ('غير منطبق بمبرر','teal',[('status','=','na')])])
        elif scope == 'risk':
            chart('توزيع درجات الخطر المتبقي', 'لقطة وقت العرض · التقييمات المعتمدة فقط؛ الفئات درجات وليست حدود شهية معتمدة',
                  'dmc.audit.risk', company+[('state','=','approved')],
                  [('1–4','green',[('residual_score','<',5)]),('5–9','teal',[('residual_score','>=',5),('residual_score','<',10)]),
                   ('10–14','amber',[('residual_score','>=',10),('residual_score','<',15)]),('15 فأكثر','red',[('residual_score','>=',15)])])
            chart('حالة تقييم المخاطر', 'لقطة وقت العرض · سجل المخاطر',
                  'dmc.audit.risk',company,[('قيد التقييم','neutral',[('state','=','draft')]),('معتمد','teal',[('state','=','approved')]),('مغلق','green',[('state','=','closed')])])
            chart('نتائج تحقق الالتزام المعتمدة', 'الفترة المختارة · نتائج التحقق المسجلة والمعتمدة فقط',
                  'dmc.erm.compliance.check', company+[('state','=','approved')]+e.dates('check_date'),
                  [('ملتزم','green',[('result','=','compliant')]),
                   ('جزئي','amber',[('result','=','partial')]),
                   ('غير ملتزم','red',[('result','=','noncompliant')])])
        elif scope == 'quality':
            chart('حالة الفحوصات المسجلة خلال الفترة', 'الفترة المختارة بحسب تاريخ الفحص · الحالة وقت العرض',
                  'dmc.trade.quality.inspection',company+e.dates('inspection_date',True),
                  [('مسودة','neutral',[('state','=','draft')]),('بانتظار الاعتماد','amber',[('state','=','review')]),
                   ('مقبولة','green',[('state','=','accepted')]),('مرفوضة','red',[('state','=','rejected')])])
            chart('متابعة عدم المطابقة المرتبطة بالفحوصات', 'لقطة وقت العرض · حالات عدم المطابقة ذات فحص مرتبط',
                  'mgmtsystem.nonconformity',company+[('dmc_trade_inspection_id','!=',False)],
                  [('مفتوحة','amber',[('state','!=','done')]),('مغلقة','green',[('state','=','done')])])
        elif scope == 'control':
            chart('نتيجة مصادقات الإقفال المعتمدة', 'الفترة المختارة بحسب تاريخ القطع · المعتمدة فقط',
                  'dmc.audit.financial.close',company+[('state','=','approved')]+e.dates('cutoff'),
                  [('مطابقة','green',[('match_state','=','matched')]),('فروق','red',[('match_state','=','difference')]),
                   ('حالة أخرى تحتاج مراجعة','amber',[('match_state','not in',['matched','difference'])])])
            chart('سير عمل مصادقات الإقفال', 'لقطة وقت العرض · جميع المصادقات المسجلة',
                  'dmc.audit.financial.close',company,[('مسودة','neutral',[('state','=','draft')]),
                  ('مراجعة','amber',[('state','=','review')]),('معتمدة','green',[('state','=','approved')]),
                  ('مرفوضة','red',[('state','=','rejected')])])
        return result

    def _workspace_cards(self):
        self.ensure_one()
        if self.department_scope != 'overview' or not self.calculated_at:
            return []
        self._check_workspace()
        cards = []
        for area, label in AREAS:
            if self.env.user.has_group(GROUPS[area]):
                lines = self.line_ids.filtered(lambda line: line.area == area)
                cards.append(dict(key='area:'+area,title=label,**dashboard_chart_payload(lines)))
        for key,(label,group,codes) in WORKSPACES.items():
            if workspace_allowed(self.env.user,key):
                lines = self.line_ids.filtered(lambda line: line.code in codes)
                cards.append(dict(key=key,title=label,**dashboard_chart_payload(lines)))
        return cards



    dashboard_title=fields.Char(compute='_compute_dashboard_summary',string='لوحة الأداء')
    dashboard_subtitle=fields.Char(compute='_compute_dashboard_summary',string='نطاق اللوحة')
    dashboard_total=fields.Integer(compute='_compute_dashboard_summary',string='إجمالي المؤشرات')
    dashboard_targets=fields.Integer(compute='_compute_dashboard_summary',string='أهداف قابلة للتقييم')
    dashboard_without_target=fields.Integer(compute='_compute_dashboard_summary',string='مؤشرات قابلة للقياس بلا هدف')
    dashboard_coverage=fields.Float(compute='_compute_dashboard_summary',string='تغطية البيانات الفعلية %')
    dashboard_calculable_rate=fields.Float(compute='_compute_dashboard_summary',string='قابلية الاحتساب %')
    dashboard_calculable_label=fields.Char(compute='_compute_dashboard_summary',string='قابلية الاحتساب')
    dashboard_zero_sample=fields.Integer(compute='_compute_dashboard_summary',string='مصدر قابل للاحتساب دون سجلات')
    dashboard_populated=fields.Integer(compute='_compute_dashboard_summary',string='مؤشرات لها سجلات فعلية')
    dashboard_target_rate=fields.Float(compute='_compute_dashboard_summary',string='تحقيق المستهدفات %')
    dashboard_target_label=fields.Char(compute='_compute_dashboard_summary',string='تحقيق المستهدفات')
    dashboard_coverage_label=fields.Char(compute='_compute_dashboard_summary',string='تغطية البيانات')
    dashboard_risk_available=fields.Boolean(compute='_compute_risk_summary')
    dashboard_high_risk=fields.Integer(compute='_compute_risk_summary',string='مخاطر متبقية مرتفعة')
    dashboard_overdue_findings=fields.Integer(compute='_compute_risk_summary',string='ملاحظات متأخرة')
    dashboard_open_findings=fields.Integer(compute='_compute_risk_summary',string='ملاحظات مفتوحة')
    dashboard_high_risk_label=fields.Char(compute='_compute_risk_summary',string='مخاطر متبقية مرتفعة')
    dashboard_open_findings_label=fields.Char(compute='_compute_risk_summary',string='ملاحظات مفتوحة')
    dashboard_overdue_findings_label=fields.Char(compute='_compute_risk_summary',string='ملاحظات متأخرة')
    @api.depends('area_filter','company_id','calculated_at','department_scope')
    def _compute_risk_summary(self):
        by_area={'inventory':['INV'],'hr':['HRM'],'sales':['SLS'],'purchase':['PUR'],'logistics':['IMP','PKG','SEA','PRT','GAT'],'transport':['TRN'],'collections':['CRD'],'finance':['FIN','FCM','TRS'],'grc':['GOV','QMS','HSE','ENV','IT','KPI','CMP'],'construction':['CON'],'assets':['AST','WLT'],'manufacturing':['MFG']}
        for r in self:
            r.dashboard_risk_available=False;r.dashboard_high_risk=0;r.dashboard_overdue_findings=0;r.dashboard_open_findings=0
            r.dashboard_high_risk_label='—';r.dashboard_open_findings_label='—';r.dashboard_overdue_findings_label='—'
            if r.department_scope and r.department_scope not in ('overview','risk'):continue
            if not r.calculated_at or r.company_id not in self.env.companies or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager'):continue
            base=[('company_id','=',r.company_id.id)]
            rd=base+[('state','=','approved')]
            fd=base+[('dmc_audit_due_date','!=',False)]
            if r.area_filter:
                codes=by_area[r.area_filter];rd+=[('process_id.code','in',codes)];fd+=[('audit_ids.dmc_process_id.code','in',codes)]
            try:
                risk_model=self.env['dmc.audit.risk'].with_company(r.company_id)
                finding_model=self.env['mgmtsystem.nonconformity'].with_company(r.company_id)
                risks=risk_model.search_count(rd)
                findings=finding_model.search_count(fd)
                r.dashboard_high_risk=risk_model.search_count(rd+[('residual_score','>=',15)])
                r.dashboard_open_findings=finding_model.search_count(fd+[('state','!=','done')])
                r.dashboard_overdue_findings=finding_model.search_count(fd+[('state','!=','done'),('dmc_audit_due_date','<',fields.Date.context_today(r))])
                if risks:
                    r.dashboard_high_risk_label=str(r.dashboard_high_risk)
                if findings:
                    r.dashboard_open_findings_label=str(r.dashboard_open_findings)
                    r.dashboard_overdue_findings_label=str(r.dashboard_overdue_findings)
                r.dashboard_risk_available=True
            except AccessError:continue
    @api.depends('area_filter','department_scope','line_ids.status','line_ids.target_status','line_ids.target_set','line_ids.sample_count')
    def _compute_dashboard_summary(self):
        labels=dict(AREAS)
        for r in self:
            r.dashboard_title=('لوحة '+WORKSPACES[r.department_scope][0]) if r.department_scope in WORKSPACES else ('لوحة القيادة التنفيذية لجميع الإدارات' if r.department_scope=='overview' else ('لوحة أداء '+labels[r.area_filter] if r.area_filter else 'لوحة القيادة التنفيذية'))
            r.dashboard_subtitle='الفترة المختارة، مؤشرات من المصدر الأصلي أو اعتماد موثق'
            total=len(r.line_ids)
            measured=r.line_ids.filtered(lambda l:l.status in ('measured','verified'))
            populated=measured.filtered(lambda l:l.sample_count>0)
            comparable=populated.filtered(lambda l:l.target_set and l.target_status in ('محقق','دون الهدف'))
            met=len(comparable.filtered(lambda l:l.target_status=='محقق'))
            r.dashboard_total=total
            r.dashboard_targets=len(comparable)
            r.dashboard_without_target=len(populated.filtered(lambda l:not l.target_set))
            r.dashboard_zero_sample=len(measured-populated)
            r.dashboard_populated=len(populated)
            r.dashboard_calculable_rate=100*len(measured)/total if total else 0
            r.dashboard_calculable_label=f'{r.dashboard_calculable_rate:.1f}%' if total else '—'
            r.dashboard_coverage=100*len(populated)/total if total else 0
            r.dashboard_target_rate=100*met/len(comparable) if comparable else 0
            r.dashboard_target_label=f'{r.dashboard_target_rate:.1f}%' if comparable else '—'
            r.dashboard_coverage_label=f'{r.dashboard_coverage:.1f}%' if total else '—'
    def action_calculate(self):
        result=super().action_calculate()
        result['name']=self.dashboard_title
        return result
    def action_open_trend(self):
        self.ensure_one();self.check_access('read')
        if self.company_id not in self.env.companies or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager'):
            raise AccessError('تتطلب المقارنة مراجعات إدارية معتمدة وصلاحية القراءة.')
        return {'type':'ir.actions.act_window','name':'مقارنة المؤشرات المعتمدة','res_model':'dmc.grc.kpi.trend','view_mode':'form','target':'new','context':{'default_company_id':self.company_id.id,'default_date_from':self.date_from,'default_date_to':self.date_to}}

class ExecutiveResult(models.TransientModel):
    _inherit='dmc.trade.kpi.result'
    card_status=fields.Selection([('good','محقق'),('attention','دون الهدف'),('observed','قابل للقياس'),('empty','لا سجلات مطابقة'),('unknown','بيانات غير كافية'),('restricted','غير مصرح')],compute='_compute_card_status',string='حالة الأداء')
    @api.depends('status','target_status','sample_count')
    def _compute_card_status(self):
        for r in self:
            r.card_status='restricted' if r.status=='restricted' else 'unknown' if r.status not in ('measured','verified') else 'empty' if r.sample_count==0 else 'good' if r.target_status=='محقق' else 'attention' if r.target_status=='دون الهدف' else 'observed'
    population_available=fields.Boolean(compute='_compute_population_available')
    @api.depends('status','review_id.company_id','review_id.date_from','review_id.date_to','review_id.timezone','code')
    def _compute_population_available(self):
        for r in self:
            r.population_available=False
            w=r.review_id
            if r.status != 'measured' or not w.company_id or w.company_id not in self.env.companies:
                continue
            if not kpi_has_source_access(self.env.user,r.definition_id):
                continue
            e=MetricEngine(w)
            if r.code in HR_NATIVE_CODES:
                spec=hr_metric_spec(e,r.code)
                r.population_available=bool(spec and spec[2] and spec[3] in ('count','sum_overtime','episodes'))
            elif r.code=='COL02':
                r.population_available=True
            else:
                spec=e.workspace_metric_spec(r.code) or e.exception_metric_spec(r.code)
                r.population_available=bool(spec and spec[2] and not spec[3])
    def action_open_population(self):
        self.ensure_one();self.check_access('read')
        w=self.review_id
        if w.company_id not in self.env.companies or self.status!='measured' or not kpi_has_source_access(self.env.user,self.definition_id):
            raise AccessError('مجتمع القياس غير متاح للصلاحية الحالية.')
        e=MetricEngine(w)
        if self.code in HR_NATIVE_CODES:
            return hr_source_action(e,self.code,population=True) or self.action_reference()
        if self.code=='COL02':
            model='account.move.line'
            domain=e.company()+[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','>',0),('date','<=',e.today)]
        else:
            spec=e.workspace_metric_spec(self.code) or e.exception_metric_spec(self.code)
            if not spec or not spec[2] or spec[3]:
                return self.action_open_source()
            model,domain,_,_=spec
        e.model(model).check_access('read')
        return {'type':'ir.actions.act_window','name':'مجتمع القياس للمؤشر','res_model':model,'view_mode':'list,form',
                'views':[(False,'list'),(False,'form')],'domain':domain,'target':'current'}

    def action_reference(self):
        self.ensure_one();self.check_access('read')
        if self.review_id.company_id not in self.env.companies:raise AccessError('الشركة غير مصرح بها.')
        self.definition_id.check_access('read')
        return {'type':'ir.actions.act_window','name':'تعريف المؤشر ومصدر القياس','res_model':'dmc.trade.kpi.definition','res_id':self.definition_id.id,'view_mode':'form','target':'new'}
    def action_open_source(self):
        self.ensure_one();self.check_access('read');w=self.review_id
        if w.company_id not in self.env.companies or not kpi_has_source_access(self.env.user,self.definition_id) or self.status=='restricted':
            raise AccessError('صلاحية مدير التطبيق الأصلي والشركة مطلوبة.')
        if self.status not in ('measured','verified'):
            return self.action_reference()
        if self.status=='verified':
            obs=self.env['dmc.trade.kpi.evidence'].search([('definition_id','=',self.definition_id.id),('company_id','=',w.company_id.id),('date_from','=',w.date_from),('date_to','=',w.date_to),('state','=','approved')],limit=1)
            if not obs:return self.action_reference()
            return {'type':'ir.actions.act_window','name':'مصدر القياس المعتمد','res_model':obs._name,'res_id':obs.id,'view_mode':'form','target':'current'}
        e=MetricEngine(w);company=e.company();k=self.code;model=None;domain=[]
        if k in HR_NATIVE_CODES:
            return hr_source_action(e,k) or self.action_reference()
        workspace_metric = e.workspace_metric_spec(k) or e.exception_metric_spec(k)
        if workspace_metric:
            model, base, numerator, ratio = workspace_metric
            domain = base if ratio else base + numerator
        elif k == 'GRC16':
            model='mgmtsystem.nonconformity';domain=company+[('dmc_audit_due_date','>=',w.date_from),('dmc_audit_due_date','<=',min(w.date_to,e.today))]
        elif k == 'GRC01':
            model='mgmtsystem.audit';domain=company+[('dmc_process_id','!=',False)]+e.dates('dmc_planned_end')
        elif k == 'GRC03':
            model='mgmtsystem.audit';domain=company+[('dmc_stage','=','issued')]+e.dates('closing_date',True)
        elif k in ('GRC07','GRC12'):
            model='dmc.audit.risk.control';domain=company+[('risk_id.state','=','approved'),('effectiveness','!=' if k=='GRC07' else '=','not_tested')]
        elif k == 'GRC10':
            model='mgmtsystem.review.line';domain=company+[('review_id.dmc_managed','=',True),('review_id.state','=','done'),('dmc_decision_kind','=','action'),('action_id.date_deadline','<',e.today),('action_id.stage_id.is_ending','=',False)]
        elif k in ('COL01','COL02','COL03','COL09','COL06'):
            model='account.move.line';domain=company+[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','>',0),('date','<=',e.today)]
            if k=='COL02':domain += [('date_maturity','<',e.today)]
        elif k in ('COL07','COL08'):
            model='dmc.collection.case';domain=company+[('state','!=','closed')]
            domain += [('next_followup','<',e.today)] if k=='COL07' else [('promise_date','<',e.today),('promise_amount','>',0)]
        elif k=='COL04':
            model='account.payment';domain=company+[('state','=','paid'),('payment_type','=','inbound'),('partner_type','=','customer')]+e.dates('date')
        elif k in ('INV01','INV07'):
            model='stock.quant';domain=company+[('location_id.usage','=','internal')]
            if k=='INV07':domain += [('owner_id','=',False),('quantity','<',0)]
        elif k=='HR01':
            model='hr.employee';domain=company+[('active','=',True)]
        elif k in ('HR02','HR06'):
            e.require('hr_attendance.group_hr_attendance_manager');model='hr.attendance';domain=[('employee_id.company_id','=',w.company_id.id)]
            if k=='HR02':domain += [('check_out','!=',False)]+e.dates('date')
            else:
                from datetime import timedelta
                domain += [('check_out','=',False),('check_in','<',fields.Datetime.now()-timedelta(hours=24))]
        elif k=='HR03':
            e.require('hr_holidays.group_hr_holidays_manager');model='hr.leave';domain=company+[('state','=','validate')]+e.dates('request_date_from')
        elif k=='SAL01':
            model='sale.order';domain=company+[('state','=','sale')]+e.dates('date_order',True)
        elif k=='SAL06':
            model='sale.order.line';domain=company+[('order_id.state','=','sale'),('display_type','=',False),('product_id','!=',False),('product_uom_qty','>',0)]+e.dates('order_id.date_order',True)
        elif k=='SAL02':
            e.require('account.group_account_manager');model='account.move';domain=company+[('state','=','posted'),('move_type','in',['out_invoice','out_refund'])]+e.dates('date')
        elif k in ('INV02','INV03','SAL03','SAL04','PUR03','PUR04','LOG01','LOG02','LOG03'):
            e.require('stock.group_stock_manager')
            model='stock.picking';picking_codes=['internal'] if k.startswith('INV') else ['outgoing'] if k.startswith('SAL') else ['incoming','outgoing'] if k=='LOG03' else ['incoming']
            domain=company+[('picking_type_code','in',picking_codes)]
            domain += [('state','not in',['done','cancel']),('scheduled_date','<',fields.Datetime.now())] if k in ('INV03','SAL04','PUR04') else [('state','=','done')]+e.dates('date_done',True)
        elif k=='PUR01':
            model='purchase.order';domain=company+[('state','=','purchase')]+e.dates('date_approve',True)
        elif k=='PUR02':
            e.require('account.group_account_manager');model='account.move';domain=company+[('state','=','posted'),('move_type','in',['in_invoice','in_refund'])]+e.dates('date')
        elif k=='PUR05':
            e.require('mgmtsystem.group_mgmtsystem_viewer');model='dmc.trade.quality.inspection';domain=company+[('phase','=','receipt'),('purchase_id','!=',False),('state','in',['accepted','rejected'])]+e.dates('reviewed_at',True)
        elif k in ('FIN01','FIN02','FIN03','FIN04','FIN05','FIN06'):
            e.require('account.group_account_manager');model='account.move.line'
            types={'FIN01':['income'],'FIN02':['expense_direct_cost'],'FIN03':['income','expense_direct_cost'],'FIN04':['income','income_other','expense','expense_depreciation','expense_direct_cost'],'FIN05':['asset_cash','asset_receivable','asset_current','asset_prepayments','liability_current','liability_payable','liability_credit_card'],'FIN06':['asset_cash','asset_receivable','asset_current','asset_prepayments','liability_current','liability_payable','liability_credit_card']}[k]
            domain=company+[('parent_state','=','posted'),('account_id.account_type','in',types)]+(e.dates('date') if k in ('FIN01','FIN02','FIN03','FIN04') else [('date','<=',e.today)])
        elif k in ('GRC04','GRC05','GRC13'):
            model='dmc.audit.risk';domain=company+[('state','=','approved')]
            domain += [('review_due','<',e.today)] if k=='GRC05' else [('residual_score','>=',15)]
            if k=='GRC13':domain += [('dmc_risk_category','=','environment')]
        elif k in ('GRC06','GRC08'):
            model='mgmtsystem.nonconformity';domain=company+[('dmc_audit_due_date','!=',False)]
            domain += [('dmc_audit_due_date','<',e.today),('state','!=','done')] if k=='GRC06' else [('state','=','done')]+e.dates('closing_date',True)
        elif k=='GRC02':
            model='mgmtsystem.audit';domain=company+[('dmc_stage','=','issued')]+e.dates('closing_date',True)
        elif k=='GRC09':
            model='dmc.audit.analysis';domain=company+[('analysis_status','=','signals')]+e.dates('run_at',True)
        elif k=='GRC11':
            model='mgmtsystem.review';domain=company+[('dmc_stage','=','issued')]+e.dates('dmc_approved_at',True)
        if not model:return self.action_reference()
        if model not in self.env:return self.action_reference()
        self.env[model].check_access('read')
        return {'type':'ir.actions.act_window','name':'المعاملات الأصلية للمؤشر','res_model':model,'view_mode':'list,form','views':[(False,'list'),(False,'form')],'domain':domain,'target':'current'}

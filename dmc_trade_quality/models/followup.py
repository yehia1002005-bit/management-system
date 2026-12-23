# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock,MANAGER

KINDS=[('risk','مراجعة خطر'),('audit','مهمة تدقيق'),('finding','معالجة ملاحظة'),('decision','قرار مراجعة الإدارة'),('close','فرق مصادقة مالية'),('collection','متابعة تحصيل'),('promise','وعد سداد يستوجب المراجعة')]
SOURCES=dict(risk='dmc.audit.risk',audit='mgmtsystem.audit',finding='mgmtsystem.nonconformity',decision='mgmtsystem.action',close='dmc.audit.financial.close',collection='dmc.collection.case',promise='dmc.collection.case')

class CompanyFollowup(models.Model):
    _inherit='res.company'
    dmc_followup_enabled=fields.Boolean(string='تحديث تنبيهات الرقابة المجدولة')
class SettingsFollowup(models.TransientModel):
    _inherit='res.config.settings'
    dmc_followup_enabled=fields.Boolean(related='company_id.dmc_followup_enabled',readonly=False)

class FollowupSignal(models.Model):
    _name='dmc.audit.followup.signal'
    _description='متابعة الاستحقاقات والتصعيد الرقابي'
    _order='state,overdue_days desc,id desc'
    name=fields.Char(required=True,readonly=True,string='الموضوع')
    company_id=fields.Many2one('res.company',required=True,index=True,readonly=True,string='الشركة')
    kind=fields.Selection(KINDS,required=True,readonly=True,index=True,string='المصدر')
    source_id=fields.Integer(required=True,readonly=True,string='معرف المستند الأصلي')
    owner_id=fields.Many2one('res.users',readonly=True,string='مسؤول المتابعة')
    reviewer_id=fields.Many2one('res.users',readonly=True,string='مسؤول التصعيد')
    due=fields.Date(required=True,readonly=True,string='تاريخ الاستحقاق')
    overdue_days=fields.Integer(readonly=True,string='أيام التأخير')
    escalation=fields.Selection([('due','متأخر'),('warning','تصعيد للمسؤول'),('critical','تصعيد عاجل')],readonly=True,string='مستوى التصعيد')
    state=fields.Selection([('open','قيد المتابعة'),('resolved','انتهت إشارة التأخير')],default='open',required=True,readonly=True,index=True,string='الحالة')
    first_seen=fields.Datetime(readonly=True,string='بداية المتابعة')
    last_checked=fields.Datetime(readonly=True,string='آخر تحقق')
    _unique_source=models.Constraint('UNIQUE(company_id,kind,source_id)','تنبيه المصدر موجود بالفعل.')
    @api.model_create_multi
    def create(self,vals):raise AccessError('التنبيه يولد من المستند الأصلي.')
    def write(self,vals):raise AccessError('تُحدّث حالة التنبيه من المصدر الأصلي.')
    def unlink(self):raise AccessError('سجل التنبيهات محفوظ.')
    def action_open_source(self):
        self.ensure_one();self.check_access('read')
        source=self.env[SOURCES[self.kind]].browse(self.source_id).exists()
        if not source:raise ValidationError('المصدر غير متاح.')
        source.check_access('read')
        if source.company_id!=self.company_id:raise AccessError('الشركة غير متطابقة.')
        return {'type':'ir.actions.act_window','res_model':source._name,'res_id':source.id,'view_mode':'form','target':'current'}
    @api.model
    def _refresh(self,company):
        if company not in self.env.companies or not self.env.user.has_group(MANAGER):
            raise AccessError('تحديث التنبيهات لمدير التدقيق في الشركة المصرح بها.')
        lock(company)
        today=fields.Date.context_today(self)
        now=fields.Datetime.now()
        dom=[('company_id','=',company.id)]
        m=self.with_company(company)
        def get(model,extra):
            return self.env[model].with_company(company).search(dom+extra,limit=5001)
        def result(kind,rows,due,owner,reviewer):
            if len(rows)>5000:raise ValidationError('مجتمع التنبيهات يتجاوز 5000؛ راجع نطاق البيانات.')
            return [(kind,r.id,r.display_name,due(r),owner(r),reviewer(r)) for r in rows]
        items=[]
        items+=result('risk',get('dmc.audit.risk',[('state','=','approved'),('review_due','<',today)]),lambda r:r.review_due,lambda r:r.owner_id,lambda r:r.approved_by)
        items+=result('audit',get('mgmtsystem.audit',[('dmc_process_id','!=',False),('dmc_program_id.state','=','approved'),('state','!=','done'),('dmc_planned_end','<',today)]),lambda r:r.dmc_planned_end,lambda r:r.user_id,lambda r:r.dmc_reviewer_id)
        items+=result('finding',get('mgmtsystem.nonconformity',[('state','!=','done'),('dmc_audit_due_date','<',today)]),lambda r:r.dmc_audit_due_date,lambda r:r.responsible_user_id,lambda r:r.manager_user_id)
        # Only approved management decisions, via native action.
        checked={'risk','audit','finding'}
        if self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager'):
            lines=get('mgmtsystem.review.line',[('review_id.dmc_stage','=','issued'),('dmc_decision_kind','=','action'),('action_id.date_deadline','<',today),('action_id.stage_id.is_ending','=',False)])
            actions=lines.action_id
            items+=result('decision',actions,lambda r:r.date_deadline,lambda r:r.user_id,lambda r:False)
            checked.add('decision')
        if self.env.user.has_group('account.group_account_manager'):
            items+=result('close',get('dmc.audit.financial.close',[('state','=','approved'),('match_state','=','difference'),('retest_of_id','=',False),('remediation_closed_at','=',False),('action_due','<',today)]),lambda r:r.action_due,lambda r:r.action_owner_id,lambda r:r.approved_by)
            checked.add('close')
            items+=result('collection',get('dmc.collection.case',[('state','!=','closed'),('next_followup','<',today)]),lambda r:r.next_followup,lambda r:r.assigned_id,lambda r:False)
            items+=result('promise',get('dmc.collection.case',[('state','!=','closed'),('promise_date','<',today),('promise_amount','>',0)]),lambda r:r.promise_date,lambda r:r.assigned_id,lambda r:False)
            checked.update({'collection','promise'})
        existing=m.search(dom+[('kind','in',list(checked))])
        index={(r.kind,r.source_id):r for r in existing}
        seen=set()
        for k,i,name,due,owner,reviewer in items:
            key=(k,i);seen.add(key);days=(today-due).days
            vals={'name':name,'due':due,'owner_id':owner.id if owner else False,'reviewer_id':reviewer.id if reviewer else False,
                'overdue_days':days,'escalation':'critical' if days>=30 else 'warning' if days>=7 else 'due','last_checked':now,'state':'open'}
            if key in index:super(FollowupSignal,index[key]).write(vals)
            else:super(FollowupSignal,m).create(dict(vals,company_id=company.id,kind=k,source_id=i,first_seen=now))
        for r in existing.filtered(lambda r:r.state=='open' and (r.kind,r.source_id) not in seen):
            super(FollowupSignal,r).write({'state':'resolved','last_checked':now})
        return len(seen)
    @api.model
    def _cron_refresh(self):
        for company in self.env.companies.filtered('dmc_followup_enabled'):
            self._refresh(company)

class FollowupRefresh(models.TransientModel):
    _name='dmc.audit.followup.refresh'
    _description='تحديث لوحة التنبيهات والرقابة'
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,required=True,string='الشركة')
    def action_refresh(self):
        self.ensure_one();self.env['dmc.audit.followup.signal']._refresh(self.company_id)
        return {'type':'ir.actions.act_window','name':'متابعة الاستحقاقات والتصعيد الرقابي','res_model':'dmc.audit.followup.signal','view_mode':'list,form,pivot,graph','domain':[('company_id','=',self.company_id.id)],'target':'current'}

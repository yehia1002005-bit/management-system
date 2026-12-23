from dateutil.relativedelta import relativedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from .audit import AUDITOR, MANAGER, guard_initial_defaults, lock

class AuditQualityAssessment(models.Model):
    _name='dmc.audit.quality.assessment'
    _description='تقييم جودة وظيفة التدقيق الداخلي'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='period_to desc,id desc'
    name=fields.Char(required=True,string='عنوان التقييم')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    kind=fields.Selection([('ongoing','متابعة مستمرة'),('internal','تقييم داخلي دوري'),('external','تقييم خارجي مستقل')],required=True,default='internal',string='نوع التقييم')
    period_from=fields.Date(required=True,string='من تاريخ')
    period_to=fields.Date(required=True,string='إلى تاريخ')
    prepared_by=fields.Many2one('res.users',required=True,default=lambda s:s.env.user,readonly=True,string='المعد')
    assessor_id=fields.Many2one('res.users',string='المقيم الداخلي')
    external_assessor=fields.Char(string='اسم المقيم أو الجهة الخارجية')
    qualification=fields.Text(string='أدلة الكفاءة والمؤهلات والاستقلال')
    scope=fields.Text(required=True,string='النطاق ومعايير IIA المطبقة')
    methodology=fields.Text(required=True,string='المنهجية ومجتمع وعينة التقييم')
    conclusion=fields.Selection([('not_assessed','غير مقيم'),('conforms','استنتاج المقيم: مطابقة'),('partial','استنتاج المقيم: مطابقة جزئية'),('nonconforms','استنتاج المقيم: عدم مطابقة')],required=True,default='not_assessed',string='استنتاج المقيم (ليس شهادة آلية)')
    result_summary=fields.Text(string='نتائج الجودة والأداء ومواطن التحسين')
    evidence_ref=fields.Char(string='مرجع تقرير وأدلة التقييم')
    evidence=fields.Binary(attachment=False,string='وثيقة التقييم')
    board_ref=fields.Char(string='مرجع إبلاغ المجلس والإدارة العليا')
    board_evidence=fields.Binary(attachment=False,string='دليل الإبلاغ أو المحضر')
    action_ids=fields.Many2many('mgmtsystem.action','dmc_audit_qaip_action_rel',string='إجراءات التحسين والمتابعة')
    state=fields.Selection([('draft','مسودة'),('submitted','بانتظار الاعتماد'),('approved','موثق ومعتمد'),('closed','أغلقت المتابعة')],required=True,readonly=True,default='draft',tracking=True)
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المعتمد المستقل')
    approved_at=fields.Datetime(readonly=True,copy=False,string='تاريخ الاعتماد')
    next_due=fields.Date(readonly=True,copy=False,string='الاستحقاق التالي')
    @api.constrains('company_id','period_from','period_to','assessor_id','action_ids')
    def _check_qaip(self):
        for r in self:
            if r.company_id not in self.env.companies or r.period_from>r.period_to or r.period_to>fields.Date.context_today(r):
                raise ValidationError('حدد شركة مصرحًا بها وفترة تاريخية صحيحة.')
            if (r.assessor_id and r.company_id not in r.assessor_id.company_ids) or any(a.company_id!=r.company_id for a in r.action_ids):
                raise ValidationError('المقيم والإجراءات يجب أن ينتموا للشركة المعنية.')
    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{'state':'draft','prepared_by':self.env.uid,'approved_by':False,'approved_at':False,'next_due':False})
        return super().create(vals_list)
    def write(self,vals):
        self.check_access('write'); lock(self)
        if {'state','prepared_by','approved_by','approved_at','next_due'}.intersection(vals) or any(r.state!='draft' for r in self):
            raise AccessError('تقييم الجودة المقدم أو المعتمد محمي؛ أنشئ مراجعة جديدة عند التغيير.')
        return super().write(vals)
    def unlink(self):
        self.check_access('unlink'); lock(self)
        if any(r.state!='draft' for r in self): raise AccessError('لا يحذف تقييم مقدم أو معتمد.')
        return super().unlink()
    def action_submit(self):
        self.ensure_one(); self.check_access('write'); lock(self); self._check_qaip()
        if self.state!='draft' or self.prepared_by!=self.env.user or not self.env.user.has_group(AUDITOR): raise AccessError('المعد المخول يقدم تقييمه فقط.')
        if (self.kind=='external' and (not self.external_assessor or not self.qualification)) or (self.kind!='external' and (not self.assessor_id or not self.qualification)) or self.conclusion=='not_assessed' or not all([self.result_summary,self.evidence_ref,self.evidence,self.board_ref,self.board_evidence]) or (self.conclusion!='conforms' and not self.action_ids):
            raise ValidationError('استكمل المؤهلات والاستقلال والأدلة ونتيجة التقييم وإبلاغ المجلس وإجراءات التحسين.')
        return super().write({'state':'submitted'})
    def action_approve(self):
        self.ensure_one(); self.check_access('write'); lock(self); self._check_qaip()
        if self.state!='submitted' or not self.env.user.has_group(MANAGER) or self.env.user in (self.prepared_by|self.assessor_id):
            raise AccessError('يتطلب التقييم اعتمادًا مستقلاً عن المعد والمقيم.')
        delta=relativedelta(years=5) if self.kind=='external' else relativedelta(years=1) if self.kind=='internal' else relativedelta(months=1)
        return super().write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now(),'next_due':self.period_to+delta})
    def action_close(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='approved' or not self.env.user.has_group(MANAGER) or self.env.user in (self.prepared_by|self.assessor_id): raise AccessError('إغلاق مستقل للتقييم المعتمد فقط.')
        if any(not a.stage_id.is_ending for a in self.action_ids): raise ValidationError('أغلق وتحقق من إجراءات التحسين أولاً.')
        return super().write({'state':'closed'})

class AuditResourcePlan(models.Model):
    _inherit='dmc.audit.program'
    dmc_staff_hours=fields.Float(string='ساعات الفريق المتاحة المعتمدة')
    dmc_budget=fields.Monetary(currency_field='dmc_currency_id',string='موازنة التدقيق المعتمدة')
    dmc_currency_id=fields.Many2one(related='company_id.currency_id',readonly=True)
    dmc_budget_ref=fields.Char(string='مرجع اعتماد الموازنة (بما في ذلك صفر تكلفة خارجية)')
    dmc_competency_ref=fields.Char(string='مرجع مصفوفة الكفاءات والتدريب')
    dmc_competency_evidence=fields.Binary(attachment=False,string='مصفوفة المهارات أو دليل توزيع الفريق')
    dmc_planned_hours_total=fields.Float(compute='_compute_resource_totals',string='الساعات المخططة للمهام')
    dmc_actual_hours_total=fields.Float(compute='_compute_resource_totals',string='الساعات المنفذة الموثقة')
    @api.depends('engagement_ids.dmc_planned_hours','engagement_ids.dmc_actual_hours')
    def _compute_resource_totals(self):
        for r in self:
            r.dmc_planned_hours_total=sum(r.engagement_ids.mapped('dmc_planned_hours'))
            r.dmc_actual_hours_total=sum(r.engagement_ids.mapped('dmc_actual_hours'))
    @api.constrains('dmc_staff_hours','dmc_budget')
    def _check_resources(self):
        if any(r.dmc_staff_hours<0 or r.dmc_budget<0 for r in self): raise ValidationError('لا يجوز إدخال ساعات أو ميزانيات سالبة.')
    def action_approve(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='draft' or not self.env.user.has_group(MANAGER) or self.prepared_by==self.env.user: raise AccessError('يتطلب اعتماد البرنامج مراجعاً مستقلاً مخولاً.')
        if not (self.dmc_staff_hours>0 and self.dmc_budget_ref and self.dmc_competency_ref and self.dmc_competency_evidence) or any(a.dmc_planned_hours<=0 or not a.dmc_independence_ref or not a.dmc_conflict_check for a in self.engagement_ids) or self.dmc_planned_hours_total>self.dmc_staff_hours:
            raise ValidationError('وثق موازنة الموارد ومهارات الفريق واستقلال كل مهمة وساعات التخصيص ضمن الطاقة المعتمدة.')
        return super().action_approve()
    def write(self,vals):
        if {'dmc_staff_hours','dmc_budget','dmc_budget_ref','dmc_competency_ref','dmc_competency_evidence'}.intersection(vals) and any(r.state!='draft' for r in self):
            raise AccessError('خطة الموارد المعتمدة محمية.')
        return super().write(vals)

class AuditResourceEngagement(models.Model):
    _inherit='mgmtsystem.audit'
    dmc_planned_hours=fields.Float(string='الساعات المقدرة للمهمة')
    dmc_actual_hours=fields.Float(string='الساعات الفعلية الموثقة')
    dmc_hours_evidence=fields.Char(string='مرجع سجل الساعات الفعلية')
    dmc_independence_ref=fields.Char(string='مرجع إقرارات استقلال الفريق والمراجع')
    dmc_conflict_check=fields.Selection([('clear','لا تعارض وفق الإقرارات'),('resolved','تعارض مُعالج مع إفصاح معتمد')],string='نتيجة تقييم تعارض المصالح')
    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{'dmc_actual_hours':0.0,'dmc_hours_evidence':False})
        return super().create(vals_list)
    @api.constrains('dmc_planned_hours','dmc_actual_hours')
    def _check_hours(self):
        if any(r.dmc_planned_hours<0 or r.dmc_actual_hours<0 for r in self): raise ValidationError('الساعات لا تكون سالبة.')
    def write(self,vals):
        if {'dmc_actual_hours','dmc_hours_evidence'}.intersection(vals):
            for a in self.filtered('dmc_process_id'):
                a._dmc_require_assigned(); lock(a)
                if a.dmc_stage!='fieldwork': raise AccessError('سجل الساعات الفعلية خلال العمل الميداني فقط.')
        return super().write(vals)
    def action_dmc_submit(self):
        self.ensure_one()
        if self.dmc_process_id and (self.dmc_actual_hours<=0 or not self.dmc_hours_evidence): raise ValidationError('وثق الساعات الفعلية ومرجعها قبل تقديم التقرير.')
        return super().action_dmc_submit()

class AuditStructuredSampling(models.Model):
    _inherit='mgmtsystem.verification.line'
    dmc_population_ref=fields.Char(string='مصدر مجتمع الاختبار وفترة الاستخراج')
    dmc_sample_method=fields.Selection([('random','عشوائية'),('systematic','منهجية'),('stratified','طبقية'),('judgment','حكم مهني موثق'),('full','مجتمع كامل')],string='منهج اختيار العينة')
    dmc_sample_refs=fields.Text(string='مراجع العناصر المختبرة ومبرر التمثيل')
    def _dmc_validate_result(self,require_finding=True):
        result=super()._dmc_validate_result(require_finding)
        if self.dmc_result!='na' and not self.dmc_analysis_rule:
            if not all([self.dmc_population_ref,self.dmc_sample_method,self.dmc_sample_refs]) or (self.dmc_sample_method=='full' and self.dmc_population!=self.dmc_sample):
                raise ValidationError('وثق مصدر المجتمع وطريقة اختيار العينة ومراجع العناصر؛ اختبار المجتمع الكامل يتطلب تطابق العددين.')
        return result
    def write(self,vals):
        if {'dmc_population_ref','dmc_sample_method','dmc_sample_refs'}.intersection(vals) and any(l.dmc_finding_id for l in self):
            raise AccessError('منهجية العينة الصادرة محمية بعد تسجيل الملاحظة.')
        return super().write(vals)

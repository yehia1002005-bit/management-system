# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock, MANAGER, guard_initial_defaults

class ManagementReview(models.Model):
    _inherit='mgmtsystem.review'
    dmc_managed=fields.Boolean(string='مراجعة مؤسسية متكاملة')
    dmc_period_from=fields.Date(string='بداية الفترة محل المراجعة')
    dmc_period_to=fields.Date(string='نهاية الفترة محل المراجعة')
    dmc_stage=fields.Selection([('draft','إعداد'),('review','للاعتماد'),('issued','محضر معتمد')],default='draft',copy=False,tracking=True,string='المرحلة')
    dmc_prepared_by=fields.Many2one('res.users',readonly=True,copy=False,string='معد المحضر')
    dmc_reviewer_id=fields.Many2one('res.users',string='رئيس المراجعة / المعتمِد المستقل')
    dmc_approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='معتمد المحضر')
    dmc_approved_at=fields.Datetime(readonly=True,copy=False,string='تاريخ الاعتماد')
    dmc_audit_ids=fields.Many2many('mgmtsystem.audit',string='تقارير التدقيق الصادرة')
    dmc_risk_ids=fields.Many2many('dmc.audit.risk',string='المخاطر المعتمدة')
    dmc_input_notes=fields.Text(string='نتائج التدقيق، المخاطر، الأداء، الالتزام والموارد')
    dmc_board_ref=fields.Char(string='مرجع محضر اللجنة أو مجلس الإدارة')
    dmc_board_file=fields.Binary(attachment=False,string='محضر الاجتماع أو القرار المعتمد')
    dmc_board_filename=fields.Char(string='اسم الملف')
    dmc_board_reader_ids=fields.Many2many('res.users','dmc_review_board_reader_rel','review_id','user_id',
        string='مستلمو المحضر المعتمد المصرح لهم',copy=False,
        help='تقتصر الإتاحة الاستثنائية للنتائج المثبتة على المستلمين المعينين بعد الاعتماد المستقل، ولا تمنح صلاحية المصدر الأصلي.')
    dmc_board_disclosure_ref=fields.Char(string='مرجع تفويض إفصاح المحضر',copy=False)
    dmc_snapshot_ids=fields.One2many('dmc.grc.review.kpi','review_id',readonly=True,string='لقطة مؤشرات الأداء')
    dmc_snapshot_at=fields.Datetime(readonly=True,string='وقت تثبيت المؤشرات')
    dmc_schedule_id=fields.Many2one('dmc.management.review.schedule',copy=False,ondelete='restrict',string='المراجعة المخططة')
    dmc_supersedes_id=fields.Many2one('mgmtsystem.review',copy=False,ondelete='restrict',string='محضر سابق محل التصويب')
    dmc_revision_reason=fields.Text(copy=False,string='مبرر إصدار المحضر البديل')
    dmc_unscheduled_reason=fields.Text(copy=False,string='مبرر مراجعة غير مجدولة')
    dmc_agenda=fields.Text(string='جدول الأعمال')
    dmc_attendance_evidence=fields.Text(string='توثيق الحضور والتمثيل والنصاب حسب السياسة')
    dmc_prev_actions_review=fields.Text(string='متابعة إجراءات وقرارات المراجعات السابقة وفعاليتها')
    dmc_context_changes=fields.Text(string='تغيرات السياق والأطراف المعنية والمتطلبات')
    dmc_customer_feedback=fields.Text(string='رضا العملاء وملاحظات الأطراف المعنية')
    dmc_process_performance=fields.Text(string='أداء العمليات ومطابقة المخرجات والنتائج الرقابية')
    dmc_supplier_performance=fields.Text(string='أداء الموردين ومقدمي الخدمات الخارجيين')
    dmc_resource_adequacy=fields.Text(string='كفاية الموارد والقدرات')
    dmc_risk_action_effectiveness=fields.Text(string='فعالية الاستجابات للمخاطر والفرص')
    dmc_improvement_opportunities=fields.Text(string='فرص التحسين والتغييرات والموارد اللازمة')
    _structured_inputs=('dmc_agenda','dmc_attendance_evidence','dmc_prev_actions_review','dmc_context_changes',
        'dmc_customer_feedback','dmc_process_performance','dmc_supplier_performance','dmc_resource_adequacy',
        'dmc_risk_action_effectiveness','dmc_improvement_opportunities')
    _protected={'state','dmc_stage','dmc_prepared_by','dmc_approved_by','dmc_approved_at','dmc_snapshot_ids','dmc_snapshot_at'}

    @api.model_create_multi
    def create(self,vals):
        defaults=self.default_get(['dmc_managed','dmc_schedule_id','dmc_supersedes_id',*self._protected])
        vals=[dict(defaults,**v) for v in vals]
        plans=self.env['dmc.management.review.schedule'].browse(sorted({v['dmc_schedule_id'] for v in vals if v.get('dmc_schedule_id')}))
        plans.check_access('read');lock(plans)
        for plan in plans:
            if plan.cancelled or plan.review_ids or sum(v.get('dmc_schedule_id')==plan.id for v in vals)>1:
                raise AccessError('الخطة ملغاة أو لها محضر مرتبط؛ لا تكرر المراجعة المخططة.')
        superseded=self.browse(sorted({v['dmc_supersedes_id'] for v in vals if v.get('dmc_supersedes_id')}))
        superseded.check_access('read');lock(superseded)
        for previous in superseded:
            if self.search_count([('dmc_supersedes_id','=',previous.id),('dmc_stage','in',['draft','review'])]) or sum(v.get('dmc_supersedes_id')==previous.id for v in vals)>1:
                raise AccessError('توجد مراجعة بديلة قيد الإعداد أو المراجعة.')
        for v in vals:
            if (v.get('dmc_schedule_id') or v.get('dmc_supersedes_id')) and not v.get('dmc_managed'):
                raise ValidationError('ربط الخطة أو المحضر السابق للمراجعة المؤسسية فقط.')
            if v.get('dmc_managed') and (v.get('state','open')!='open' or v.get('dmc_stage','draft')!='draft' or any(v.get(x) for x in self._protected-{'state','dmc_stage'})):
                raise AccessError('لا يجوز إنشاء محضر مراجعة معتمد مباشرة.')
            if v.get('dmc_managed'):v['dmc_prepared_by']=self.env.uid
        records=super().create(vals)
        records._check_managed()
        return records
    @api.constrains('company_id','dmc_managed','dmc_period_from','dmc_period_to','dmc_audit_ids','dmc_risk_ids','dmc_reviewer_id','line_ids','dmc_board_reader_ids','dmc_board_disclosure_ref','dmc_schedule_id','dmc_supersedes_id')
    def _check_managed(self):
        for r in self.filtered('dmc_managed'):
            if not r.company_id or r.company_id not in self.env.companies:
                raise AccessError('حدد شركة المراجعة المصرح بها.')
            if r.dmc_period_from and r.dmc_period_to and (r.dmc_period_from>r.dmc_period_to or (r.dmc_period_to-r.dmc_period_from).days>366 or r.dmc_period_to>fields.Date.context_today(r)):
                raise ValidationError('فترة المراجعة غير صحيحة.')
            if any(a.company_id!=r.company_id or a.state!='done' or a.dmc_stage!='issued' for a in r.dmc_audit_ids):
                raise ValidationError('اربط تقارير صادرة للشركة نفسها.')
            if any(x.company_id!=r.company_id or x.state!='approved' for x in r.dmc_risk_ids):
                raise ValidationError('اربط تقييمات مخاطر معتمدة للشركة نفسها.')
            if any(l.company_id!=r.company_id for l in r.line_ids):
                raise ValidationError('يجب أن تكون جميع قرارات المراجعة في الشركة نفسها.')
            if r.dmc_schedule_id and (r.dmc_schedule_id.cancelled or
                    (r.company_id,r.dmc_period_from,r.dmc_period_to)!=(r.dmc_schedule_id.company_id,r.dmc_schedule_id.period_from,r.dmc_schedule_id.period_to)):
                raise ValidationError('المراجعة المجدولة يجب أن تتطابق مع الشركة والفترة المعتمدة في الخطة.')
            if r.dmc_supersedes_id and (r.dmc_supersedes_id==r or r.dmc_supersedes_id.dmc_stage!='issued' or
                    not r.dmc_supersedes_id.dmc_managed or r.dmc_supersedes_id.company_id!=r.company_id):
                raise ValidationError('المحضر البديل يرتبط بمحضر مؤسسي صادر للشركة نفسها.')
            if any(r.company_id not in user.company_ids for user in r.dmc_board_reader_ids):
                raise ValidationError('مستلم المحضر يجب أن يكون مخولًا لشركة المراجعة.')
            if r.dmc_reviewer_id and r.dmc_reviewer_id==r.dmc_prepared_by:
                raise ValidationError('المراجع المستقل يجب أن يختلف عن معد المحضر.')
    def write(self,vals):
        self.check_access('write');lock(self)
        controlled=self.filtered('dmc_managed')
        if controlled:
            if {'dmc_schedule_id','dmc_supersedes_id'}.intersection(vals):
                raise AccessError('مرجع الخطة والمحضر السابق محفوظ؛ أنشئ مراجعة جديدة لتغييرهما.')
            if self._protected.intersection(vals) or 'dmc_managed' in vals or any(r.dmc_stage!='draft' for r in controlled):
                raise AccessError('المحضر المقدم أو المعتمد لا يجوز تعديله مباشرة.')
            if any(r.dmc_snapshot_ids for r in controlled) and {'company_id','dmc_period_from','dmc_period_to'}.intersection(vals):
                raise AccessError('لا تغير الفترة بعد تثبيت المؤشرات؛ أنشئ مراجعة جديدة.')
        elif vals.get('dmc_managed'):
            if any(r.state!='open' for r in self) or self._protected.intersection(vals):raise AccessError('لا تحول محضرًا مغلقًا.')
            vals=dict(vals,dmc_prepared_by=self.env.uid)
        result=super().write(vals)
        self._check_managed()
        return result
    def unlink(self):
        self.check_access('unlink');lock(self)
        if any(r.dmc_managed and r.dmc_stage!='draft' for r in self):
            raise AccessError('لا تحذف محضر مراجعة مقدمًا أو معتمدًا.')
        return super().unlink()
    def action_dmc_snapshot(self):
        self.ensure_one();self.check_access('write');lock(self)
        if not self.dmc_managed or self.dmc_stage!='draft' or not self.dmc_period_from or not self.dmc_period_to:
            raise ValidationError('حدد المراجعة والفترة قبل تثبيت مؤشرات الأداء.')
        self._check_managed()
        if self.dmc_snapshot_ids:raise ValidationError('تم تثبيت لقطة المؤشرات لهذه المراجعة بالفعل.')
        wizard=self.env['dmc.trade.kpi.review'].create({'company_id':self.company_id.id,'date_from':self.dmc_period_from,'date_to':self.dmc_period_to})
        wizard.action_calculate()
        self.env['dmc.grc.review.kpi']._capture(self,wizard)
        return super(ManagementReview,self).write({'dmc_snapshot_at':fields.Datetime.now()})
    def _check_structured_review(self):
        self.ensure_one()
        if not all(self[name] and str(self[name]).strip() for name in self._structured_inputs):
            raise ValidationError('استكمل جدول الأعمال والحضور وجميع مدخلات المراجعة المنظمة؛ وثق سبب عدم الانطباق بدل تركها فارغة.')
        if not self.dmc_schedule_id and not self.dmc_unscheduled_reason:
            raise ValidationError('اربط الخطة أو سجل مبرر المراجعة غير المجدولة.')
        if self.dmc_supersedes_id and not self.dmc_revision_reason:
            raise ValidationError('وثق مبرر المحضر البديل؛ لا تغير المحضر السابق.')

    def action_dmc_revision(self):
        self.ensure_one();self.check_access('read');lock(self)
        if not self.dmc_managed or self.dmc_stage!='issued' or self.company_id not in self.env.companies:
            raise AccessError('التصويب بمحضر بديل يخص محضرًا مؤسسيًا صادرًا للشركة المصرح بها.')
        if self.search_count([('dmc_supersedes_id','=',self.id),('dmc_stage','in',['draft','review'])]):
            raise ValidationError('توجد مراجعة بديلة قيد الإعداد أو الاعتماد.')
        new=self.create({'name':('محضر بديل: '+self.reference)[:50],'date':fields.Datetime.now(),
            'company_id':self.company_id.id,'dmc_managed':True,'dmc_period_from':self.dmc_period_from,
            'dmc_period_to':self.dmc_period_to,'dmc_supersedes_id':self.id,
            'dmc_unscheduled_reason':'محضر تصويب للمراجعة الصادرة؛ يوثق المبرر في الحقل المخصص.'})
        return {'type':'ir.actions.act_window','name':'محضر مراجعة بديل','res_model':self._name,
                'res_id':new.id,'view_mode':'form','views':[(self.env.ref('mgmtsystem_review.view_mgmtsystem_review_form').id,'form')],'target':'current'}

    def action_dmc_submit(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.dmc_stage!='draft' or not self.dmc_managed or self.env.uid!=self.dmc_prepared_by.id:
            raise AccessError('إرسال المحضر للمراجعة يتطلب معده المسجل.')
        if not all([self.dmc_reviewer_id,self.dmc_period_from,self.dmc_period_to,self.dmc_snapshot_ids,self.dmc_input_notes,self.user_ids,self.conclusion,self.dmc_board_ref,self.dmc_board_file]):
            raise ValidationError('استكمل المدخلات والأدلة ومحضر اللجنة والاستنتاج والفريق واللقطة المثبتة.')
        self._check_managed()
        self._check_structured_review()
        lock(self.line_ids.action_id)
        if self.dmc_board_reader_ids and not self.dmc_board_disclosure_ref:
            raise ValidationError('وثق تفويض الإفصاح الاستثنائي للمستلمين المعينين قبل التقديم.')
        if not self.line_ids:raise ValidationError('سجل القرارات الإدارية، أو مبرر عدم الحاجة إلى قرار.')
        for line in self.line_ids:line._validate_review_decision()
        return super(ManagementReview,self).write({'dmc_stage':'review'})
    def _reviewer(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.dmc_stage!='review' or self.dmc_reviewer_id!=self.env.user or not self.env.user.has_group(MANAGER):
            raise AccessError('اعتماد المراجعة لمراجع مستقل معين.')
    def action_dmc_return(self):
        self._reviewer()
        return super(ManagementReview,self).write({'dmc_stage':'draft'})
    def button_close(self):
        records=self.filtered('dmc_managed')
        for r in records:
            r._reviewer()
            r._check_structured_review()
            lock(r.line_ids.action_id)
            if r.dmc_board_reader_ids and (not r.dmc_board_disclosure_ref or not r.env.user.has_group('account.group_account_manager')):
                raise AccessError('إفصاح المحضر المعتمد لمستلمين معينين يتطلب مرجع التفويض واعتمادًا مستقلاً من مدير المحاسبة المخول للمراجعة.')
            for l in r.line_ids:l._validate_review_decision()
            super(ManagementReview,r).write({'state':'done','dmc_stage':'issued','dmc_approved_by':self.env.uid,'dmc_approved_at':fields.Datetime.now()})
        legacy=self-records
        if legacy:return super(ManagementReview,legacy).button_close()
        return True

    def report_visible_snapshots(self):
        self.ensure_one()
        # Rendering may elevate metadata access; re-enter the actual caller's ORM.
        review=self.with_user(self.env.uid)
        review.check_access('read')
        return review.env['dmc.grc.review.kpi'].search([('review_id','=',review.id)])

class ReviewDecision(models.Model):
    _inherit='mgmtsystem.review.line'
    dmc_decision_kind=fields.Selection([('action','إجراء ومتابعة'),('risk_accept','قبول خطر معتمد'),('no_action','عدم اتخاذ إجراء مع مبرر')],string='نوع القرار')
    dmc_risk_id=fields.Many2one('dmc.audit.risk',string='الخطر محل القرار',ondelete='restrict')
    dmc_action_owner=fields.Many2one(related='action_id.user_id',string='مسؤول التنفيذ')
    dmc_action_due=fields.Date(related='action_id.date_deadline',string='تاريخ الاستحقاق')
    dmc_action_done=fields.Boolean(related='action_id.stage_id.is_ending',string='تم الإغلاق')
    def _validate_review_decision(self):
        self.ensure_one()
        if self.review_id.dmc_managed and self.company_id!=self.review_id.company_id:
            raise ValidationError('يجب أن ينتمي القرار إلى شركة المحضر نفسها.')
        if not self.dmc_decision_kind or not self.decision:raise ValidationError('حدد نوع القرار ومبرراته.')
        if self.dmc_decision_kind=='action':
            a=self.action_id
            if not a or not a.user_id or not a.date_deadline or a.company_id!=self.company_id or not a.active or a.stage_id.is_ending:
                raise ValidationError('اربط إجراءً أصليًا لنفس الشركة بمالك وتاريخ استحقاق.')
        if self.dmc_decision_kind=='risk_accept' and (not self.dmc_risk_id or self.dmc_risk_id.company_id!=self.company_id or self.dmc_risk_id.state!='approved' or self.dmc_risk_id.response!='accept'):
            raise ValidationError('قبول الخطر يتطلب تقييمًا معتمدًا وسجل قبول للشركة نفسها.')
    @api.model_create_multi
    def create(self,vals):
        defaults=self.default_get(['review_id','company_id'])
        vals=[dict(v) for v in vals]
        parents=self.env['mgmtsystem.review'].browse(sorted({
            v.get('review_id',defaults.get('review_id')) for v in vals
            if v.get('review_id',defaults.get('review_id'))}))
        parents.check_access('write');lock(parents);parents.check_access('write')
        for v in vals:
            r=parents.filtered(lambda x:x.id==v.get('review_id',defaults.get('review_id')))
            if r.dmc_managed:
                if r.dmc_stage!='draft' or r.company_id not in self.env.companies:
                    raise AccessError('لا تضف قرارًا لمحضر مقدم أو معتمد أو شركة غير مصرح بها.')
                if v.get('company_id',r.company_id.id)!=r.company_id.id:
                    raise AccessError('لا تضف قرارًا لشركة مختلفة.')
                v['review_id']=r.id
                v['company_id']=r.company_id.id
        return super().create(vals)

    def _lock_affected_reviews(self,vals=None,mode='write'):
        """Lock the source and destination reviews before locking lines.
        Re-read relationships under lock; a simultaneous legacy move may
        invalidate the initially observed parent set. In that case abort,
        rather than acquiring another parent lock out of order.
        """
        self.check_access(mode)
        current=self.review_id
        destination=self.env['mgmtsystem.review'].browse(vals['review_id']) if vals and vals.get('review_id') else self.env['mgmtsystem.review']
        parents=current|destination
        parents.check_access('write');lock(parents);lock(self)
        self.check_access(mode);parents.check_access('write')
        if self.review_id-current:
            raise AccessError('تغير المحضر المرتبط بالقرار أثناء التعديل؛ أعد المحاولة.')
        if any(r.dmc_managed and (r.dmc_stage!='draft' or r.company_id not in self.env.companies) for r in parents):
            raise AccessError('قرارات المحضر المقدم أو المعتمد محمية.')
        return parents

    def write(self,vals):
        parents=self._lock_affected_reviews(vals)
        if 'review_id' in vals and any(r.dmc_managed for r in parents):
            if any(l.review_id.id!=vals['review_id'] for l in self):
                raise AccessError('لا تنقل القرارات من محضر مؤسسي أو إليه؛ أنشئ قرارًا جديدًا في المسودة.')
        for line in self.filtered(lambda l:l.review_id.dmc_managed):
            if vals.get('company_id',line.company_id.id)!=line.review_id.company_id.id:
                raise AccessError('لا تغير شركة القرار بعيدًا عن شركة المحضر.')
        return super().write(vals)

    def unlink(self):
        self._lock_affected_reviews(mode='unlink')
        return super().unlink()

class ReviewKPI(models.Model):
    _name='dmc.grc.review.kpi'
    _description='لقطة مؤشرات مراجعة الإدارة'
    _order='area,code'
    review_id=fields.Many2one('mgmtsystem.review',required=True,index=True,ondelete='restrict',string='المراجعة')
    company_id=fields.Many2one(related='review_id.company_id',store=True,index=True)
    definition_id=fields.Many2one('dmc.trade.kpi.definition',readonly=True,ondelete='restrict',index=True,string='المؤشر المرجعي')
    period_from=fields.Date(related='review_id.dmc_period_from',store=True,index=True,string='بداية الفترة')
    period_to=fields.Date(related='review_id.dmc_period_to',store=True,index=True,string='نهاية الفترة')
    issued_at=fields.Datetime(related='review_id.dmc_approved_at',store=True,string='وقت اعتماد المراجعة')
    definition_revision=fields.Char(readonly=True,string='مراجعة تعريف القياس')
    numeric_valid=fields.Boolean(readonly=True,string='قيمة رقمية موثقة')
    target_valid=fields.Boolean(readonly=True,string='هدف رقمي معتمد')
    numeric_value=fields.Float(readonly=True,digits=(16,4),aggregator='avg',string='النتيجة')
    numeric_target=fields.Float(readonly=True,digits=(16,4),aggregator=False,string='الهدف')
    numeric_variance=fields.Float(readonly=True,digits=(16,4),aggregator=False,string='الانحراف')
    code=fields.Char(required=True,readonly=True,string='الرمز')
    name=fields.Char(required=True,readonly=True,string='المؤشر')
    area=fields.Char(required=True,readonly=True,string='المجال')
    basis=fields.Char(readonly=True,string='الأساس')
    status=fields.Char(readonly=True,string='حالة البيانات')
    value=fields.Char(readonly=True,string='القيمة')
    target=fields.Char(readonly=True,string='الهدف')
    variance=fields.Char(readonly=True,string='الانحراف')
    sample=fields.Integer(readonly=True,string='عدد السجلات')
    detail=fields.Text(readonly=True,string='ملاحظات المصدر')
    @api.model_create_multi
    def create(self,vals):raise AccessError('لقطة المؤشرات تُنشأ من لوحة الأداء الأصلية.')
    @api.model
    def _capture(self,review,wizard):
        review.check_access('write')
        if review.dmc_stage!='draft' or review.dmc_snapshot_ids or wizard.company_id!=review.company_id:
            raise AccessError('لا تعدل لقطة المراجعة.')
        from .performance import AREAS
        area=dict(AREAS)
        labels=self.env['dmc.trade.kpi.result']._fields
        status_labels=dict(labels['status']._description_selection(self.env));basis_labels=dict(self.env['dmc.trade.kpi.definition']._fields['basis']._description_selection(self.env))
        vals=[]
        for line in wizard.line_ids:
            valid=line.status in ('measured','verified') and line.sample_count>0
            comparable=valid and line.target_set and line.target_status in ('محقق','دون الهدف','متابعة')
            vals.append({'review_id':review.id,'code':line.code,'name':line.name,'area':area[line.area],
                'basis':basis_labels.get(line.basis,line.basis),'status':status_labels.get(line.status,line.status),
                'value':line.value_display if valid else '—','target':line.target_display,
                'definition_revision':'2026-12-23-v2',
                'variance':line.variance_display if comparable else '—','sample':line.sample_count,'detail':line.detail,
                'definition_id':line.definition_id.id,'numeric_valid':valid,'target_valid':line.target_set,
                'numeric_value':line.value if valid else 0,'numeric_target':line.target if line.target_set else 0,
                'numeric_variance':line.variance if comparable else 0})
        return super(ReviewKPI,self).create(vals)
    def write(self,vals):raise AccessError('لقطة المؤشرات لا تُعدّل.')
    def unlink(self):raise AccessError('لقطة المراجعة محفوظة.')


class ReviewSchedule(models.Model):
    _name='dmc.management.review.schedule'
    _description='خطة المراجعات الإدارية الدورية'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='planned_date,id'
    name=fields.Char(required=True,string='اسم المراجعة المخططة')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    period_from=fields.Date(required=True,string='بداية الفترة')
    period_to=fields.Date(required=True,string='نهاية الفترة')
    planned_date=fields.Date(required=True,string='موعد المراجعة المخطط')
    frequency=fields.Selection([('monthly','شهرية'),('quarterly','ربع سنوية'),('annual','سنوية'),('other','أخرى')],required=True,string='الدورية')
    owner_id=fields.Many2one('res.users',required=True,string='مسؤول تنظيم المراجعة')
    agenda=fields.Text(required=True,string='جدول الأعمال المخطط')
    review_ids=fields.One2many('mgmtsystem.review','dmc_schedule_id',readonly=True,string='المحاضر المرتبطة')
    cancelled=fields.Boolean(readonly=True,copy=False,string='ملغاة')
    cancel_reason=fields.Text(string='مبرر إلغاء الخطة')
    cancel_by=fields.Many2one('res.users',readonly=True,copy=False)
    cancel_at=fields.Datetime(readonly=True,copy=False)
    status=fields.Selection([('planned','مخططة'),('overdue','متأخرة'),('in_progress','قيد المراجعة'),('issued','محضر صادر'),('cancelled','ملغاة')],
        compute='_compute_status',string='حالة المراجعة المخططة')
    _unique=models.Constraint('UNIQUE(company_id,period_from,period_to)','توجد مراجعة مخططة لنفس الشركة والفترة.')
    _protected={'cancelled','cancel_by','cancel_at','review_ids'}
    @api.depends('planned_date','review_ids.dmc_stage','cancelled')
    def _compute_status(self):
        for r in self:
            r.status='cancelled' if r.cancelled else 'issued' if r.review_ids.filtered(lambda x:x.dmc_stage=='issued') else (
                'overdue' if r.planned_date and r.planned_date<fields.Date.context_today(r) else 'in_progress' if r.review_ids else 'planned')
    def _authorize(self):
        if not self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager') or any(r.company_id not in self.env.companies for r in self):
            raise AccessError('تخطيط المراجعة لمدير أنظمة الإدارة في الشركة المخولة.')
    @api.constrains('company_id','period_from','period_to','planned_date','owner_id')
    def _check(self):
        self._authorize()
        for r in self:
            if r.period_from>r.period_to or (r.period_to-r.period_from).days>366 or r.planned_date<r.period_to:
                raise ValidationError('حدد فترة صحيحة وموعد مراجعة في نهاية الفترة أو بعدها.')
            if r.company_id not in r.owner_id.company_ids:
                raise ValidationError('مسؤول المراجعة لا يملك صلاحية الشركة.')
    @api.model_create_multi
    def create(self,vals):
        guard_initial_defaults(self,vals,dict.fromkeys(self._protected,False))
        if any(self._protected.intersection(v) for v in vals):raise AccessError('بيانات إلغاء أو محاضر الخطة محمية.')
        records=super().create(vals);records._check();return records
    def write(self,vals):
        self.check_access('write');self._authorize();lock(self)
        if self._protected.intersection(vals) or any(r.cancelled or r.review_ids for r in self):
            raise AccessError('الخطة الملغاة أو ذات محضر محفوظة؛ وثق التعديل في مراجعة جديدة.')
        result=super().write(vals);self._check();return result
    def unlink(self):
        self.check_access('unlink');self._authorize();lock(self)
        if any(r.cancelled or r.review_ids for r in self):raise AccessError('الخطة الملغاة أو المرتبطة بمحضر محفوظة.')
        return super().unlink()
    def action_cancel(self):
        self.ensure_one();self.check_access('write');self._authorize();lock(self)
        if self.cancelled or self.review_ids or not self.cancel_reason:
            raise ValidationError('الإلغاء لخطة بلا محضر، ويجب توثيق المبرر.')
        return super(ReviewSchedule,self).write({'cancelled':True,'cancel_by':self.env.uid,'cancel_at':fields.Datetime.now()})
    def action_create_review(self):
        self.ensure_one();self.check_access('read');self._authorize();lock(self)
        if self.cancelled or self.review_ids:
            raise AccessError('الخطة ملغاة أو لها محضر مرتبط بالفعل.')
        if self.period_to>fields.Date.context_today(self):
            raise ValidationError('لا تثبت نتائج المراجعة قبل نهاية الفترة.')
        review=self.env['mgmtsystem.review'].create({'name':self.name[:50],'date':fields.Datetime.now(),
            'company_id':self.company_id.id,'dmc_managed':True,'dmc_period_from':self.period_from,
            'dmc_period_to':self.period_to,'dmc_schedule_id':self.id,'dmc_agenda':self.agenda})
        return {'type':'ir.actions.act_window','name':'محضر مراجعة مخططة','res_model':'mgmtsystem.review',
                'res_id':review.id,'view_mode':'form','views':[(self.env.ref('mgmtsystem_review.view_mgmtsystem_review_form').id,'form')],'target':'current'}


class ReviewAction(models.Model):
    _inherit='mgmtsystem.action'
    dmc_review_decision_ids=fields.One2many('mgmtsystem.review.line','action_id',readonly=True)
    dmc_review_controlled=fields.Boolean(compute='_compute_review_controlled',string='إجراء قرار مراجعة محمي')
    dmc_review_evidence_ref=fields.Char(string='مرجع دليل التنفيذ')
    dmc_review_evidence_file=fields.Binary(attachment=False,string='دليل تنفيذ القرار')
    dmc_review_evidence_filename=fields.Char()
    dmc_review_effectiveness_note=fields.Text(string='نتيجة تحقق فعالية الإجراء')
    dmc_review_verified_by=fields.Many2one('res.users',readonly=True,copy=False,string='مراجع الفعالية المستقل')
    dmc_review_verified_at=fields.Datetime(readonly=True,copy=False,string='تاريخ تحقق الفعالية')
    _review_verified_fields={'dmc_review_verified_by','dmc_review_verified_at'}
    _review_plan_fields={'user_id','date_deadline','company_id','active','name','description','type_action'}
    _review_evidence_fields={'dmc_review_evidence_ref','dmc_review_evidence_file','dmc_review_evidence_filename','dmc_review_effectiveness_note'}
    def _review_linked(self,issued_only=False):
        # Bounded metadata-only existence check is deliberately privilege-neutral:
        # an action owner without review read access must not bypass immutability.
        # No review fields or records are returned to the caller.
        states=['issued'] if issued_only else ['review','issued']
        domain=[('action_id','in',self.ids),('dmc_decision_kind','=','action'),
                ('review_id.dmc_managed','=',True),('review_id.dmc_stage','in',states)]
        return set(self.env['mgmtsystem.review.line'].sudo().search(domain).mapped('action_id').ids)
    @api.depends('dmc_review_decision_ids.review_id.dmc_stage')
    def _compute_review_controlled(self):
        linked=self._review_linked()
        for r in self:r.dmc_review_controlled=r.id in linked
    @api.model_create_multi
    def create(self,vals):
        guard_initial_defaults(self,vals,dict.fromkeys(self._review_verified_fields,False))
        if any(self._review_verified_fields.intersection(v) for v in vals):
            raise AccessError('لا تثبت مراجعة الفعالية مباشرة.')
        return super().create(vals)
    def write(self,vals):
        if self._review_verified_fields.intersection(vals):raise AccessError('نتيجة تحقق الفعالية محمية.')
        if self._review_plan_fields.intersection(vals) or 'stage_id' in vals or self._review_evidence_fields.intersection(vals):
            self.check_access('write');lock(self)
            linked_ids=self._review_linked()
            linked=self.filtered(lambda a:a.id in linked_ids)
            if linked and self._review_plan_fields.intersection(vals):
                raise AccessError('لا تغير التزام قرار مقدم أو صادر. سجل قرارًا جديدًا مع المبرر.')
            if linked and 'stage_id' in vals:
                stage=self.env['mgmtsystem.action.stage'].browse(vals['stage_id'])
                if stage.is_ending or any(a.dmc_review_verified_at for a in linked):
                    raise AccessError('إغلاق قرار المراجعة عبر تحقق الفعالية المستقل فقط.')
            if linked.filtered('dmc_review_verified_at') and self._review_evidence_fields.intersection(vals):
                raise AccessError('دليل الإغلاق المعتمد محفوظ.')
        return super().write(vals)
    def unlink(self):
        self.check_access('unlink');lock(self)
        if self._review_linked():raise AccessError('لا تحذف إجراء قرار مراجعة مقدم أو صادر.')
        return super().unlink()
    def action_dmc_verify_review(self):
        self.ensure_one();self.check_access('write');lock(self)
        if (self.id not in self._review_linked(issued_only=True) or self.dmc_review_verified_at or self.stage_id.is_ending or
                self.company_id not in self.env.companies or self.user_id==self.env.user or
                not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager')):
            raise AccessError('تحقق الفعالية لإجراء قرار صادر وبواسطة مراجع مستقل مخول.')
        if not all([self.dmc_review_evidence_ref,self.dmc_review_evidence_file,self.dmc_review_effectiveness_note]):
            raise ValidationError('وثق مرجع ودليل التنفيذ ونتيجة التحقق من الفعالية.')
        return super(ReviewAction,self).write({'dmc_review_verified_by':self.env.uid,'dmc_review_verified_at':fields.Datetime.now(),
            'stage_id':self.env.ref('mgmtsystem_action.stage_close').id})

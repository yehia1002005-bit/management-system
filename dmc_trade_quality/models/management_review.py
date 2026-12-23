# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock, MANAGER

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
    dmc_snapshot_ids=fields.One2many('dmc.grc.review.kpi','review_id',readonly=True,string='لقطة مؤشرات الأداء')
    dmc_snapshot_at=fields.Datetime(readonly=True,string='وقت تثبيت المؤشرات')
    _protected={'state','dmc_stage','dmc_prepared_by','dmc_approved_by','dmc_approved_at','dmc_snapshot_ids','dmc_snapshot_at'}

    @api.model_create_multi
    def create(self,vals):
        defaults=self.default_get(['dmc_managed',*self._protected])
        vals=[dict(defaults,**v) for v in vals]
        for v in vals:
            if v.get('dmc_managed') and (v.get('state','open')!='open' or v.get('dmc_stage','draft')!='draft' or any(v.get(x) for x in self._protected-{'state','dmc_stage'})):
                raise AccessError('لا يجوز إنشاء محضر مراجعة معتمد مباشرة.')
            if v.get('dmc_managed'):v['dmc_prepared_by']=self.env.uid
        records=super().create(vals)
        records._check_managed()
        return records
    @api.constrains('company_id','dmc_managed','dmc_period_from','dmc_period_to','dmc_audit_ids','dmc_risk_ids','dmc_reviewer_id','line_ids')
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
            if r.dmc_reviewer_id and r.dmc_reviewer_id==r.dmc_prepared_by:
                raise ValidationError('المراجع المستقل يجب أن يختلف عن معد المحضر.')
    def write(self,vals):
        self.check_access('write');lock(self)
        controlled=self.filtered('dmc_managed')
        if controlled:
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
    def action_dmc_submit(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.dmc_stage!='draft' or not self.dmc_managed or self.env.uid!=self.dmc_prepared_by.id:
            raise AccessError('إرسال المحضر للمراجعة يتطلب معده المسجل.')
        if not all([self.dmc_reviewer_id,self.dmc_period_from,self.dmc_period_to,self.dmc_snapshot_ids,self.dmc_input_notes,self.user_ids,self.conclusion,self.dmc_board_ref,self.dmc_board_file]):
            raise ValidationError('استكمل المدخلات والأدلة ومحضر اللجنة والاستنتاج والفريق واللقطة المثبتة.')
        self._check_managed()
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
            for l in r.line_ids:l._validate_review_decision()
            super(ManagementReview,r).write({'state':'done','dmc_stage':'issued','dmc_approved_by':self.env.uid,'dmc_approved_at':fields.Datetime.now()})
        legacy=self-records
        if legacy:return super(ManagementReview,legacy).button_close()
        return True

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
            if not a or not a.user_id or not a.date_deadline or a.company_id!=self.company_id:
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
        return super(ReviewKPI,self).create([{'review_id':review.id,'code':l.code,'name':l.name,'area':area[l.area],'basis':basis_labels.get(l.basis,l.basis),'status':status_labels.get(l.status,l.status),'value':l.value_display,'target':l.target_display,'variance':l.variance_display,'sample':l.sample_count,'detail':l.detail,'definition_id':l.definition_id.id,'numeric_valid':l.status in ('measured','verified'),'target_valid':l.target_set,'numeric_value':l.value if l.status in ('measured','verified') else 0,'numeric_target':l.target if l.target_set else 0,'numeric_variance':l.variance if l.target_set and l.sample_count>0 and l.status in ('measured','verified') else 0} for l in wizard.line_ids])
    def write(self,vals):raise AccessError('لقطة المؤشرات لا تُعدّل.')
    def unlink(self):raise AccessError('لقطة المراجعة محفوظة.')

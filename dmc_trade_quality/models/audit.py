# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

AUDITOR='mgmtsystem.group_mgmtsystem_auditor'
MANAGER='mgmtsystem.group_mgmtsystem_user_manager'
CONFIG='mgmtsystem.group_mgmtsystem_manager'
RESULTS=[('pending','لم يختبر'),('pass','مطابق / فعال'),('partial','قصور جزئي'),('fail','غير مطابق / غير فعال'),('na','غير منطبق')]
SEVERITY=[('low','منخفضة'),('medium','متوسطة'),('high','مرتفعة'),('critical','حرجة')]
_AUDIT_NC_CLOSE_TOKEN = object()

def lock(rs):
    if rs:
        rs.flush_recordset()
        # table constants are model-owned, never read from the client
        from odoo.tools import SQL
        rs.env.cr.execute(SQL("SELECT id FROM %s WHERE id IN %s ORDER BY id FOR UPDATE",SQL.identifier(rs._table),tuple(rs.ids)))
        rs.invalidate_recordset()

def guard_initial_defaults(model, values, expected):
    """Validate effective ORM defaults, including caller-supplied context and ir.default."""
    defaults = model.default_get(list(expected))
    for vals in values:
        for field, initial in expected.items():
            value = vals.get(field, defaults.get(field, initial))
            if value != initial and (value or initial):
                raise AccessError('لا يجوز تعيين حالة أو نتيجة أو بيانات اعتماد مسبقة عند الإنشاء.')

class AuditProcess(models.Model):
    _name='dmc.audit.process'
    _description='مجال التدقيق المؤسسي'
    _order='code'
    code=fields.Char(required=True,index=True,string='الرمز')
    name=fields.Char(required=True,translate=True,string='العملية')
    objective=fields.Text(required=True,string='هدف الرقابة')
    source=fields.Text(required=True,string='مصادر الأدلة')
    risk_summary=fields.Text(required=True,string='المخاطر النموذجية')
    active=fields.Boolean(default=True,string='نشط')
    control_ids=fields.One2many('dmc.audit.control','process_id',string='برنامج اختبار الرقابة')
    _unique=models.Constraint("UNIQUE(code)","رمز العملية يجب أن يكون فريدًا.")

class AuditControl(models.Model):
    _name='dmc.audit.control'
    _description='معيار اختبار رقابي'
    _order='process_id,sequence,id'
    process_id=fields.Many2one('dmc.audit.process',required=True,ondelete='restrict',index=True,string='العملية')
    code=fields.Char(required=True,index=True,string='رقم الاختبار')
    sequence=fields.Integer(default=10,string='الترتيب')
    name=fields.Char(required=True,translate=True,string='الاختبار الرقابي')
    expectation=fields.Text(required=True,string='المعيار المتوقع')
    evidence=fields.Text(required=True,string='الأدلة وطريقة الاختبار')
    reference=fields.Char(required=True,string='المرجعية')
    active=fields.Boolean(default=True,string='نشط')
    _unique=models.Constraint("UNIQUE(code)","رقم الاختبار يجب أن يكون فريدًا.")

class AuditProgram(models.Model):
    _name='dmc.audit.program'
    _description='برنامج التدقيق المبني على المخاطر'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='date_from desc,id desc'
    name=fields.Char(required=True,string='اسم البرنامج')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    date_from=fields.Date(required=True,string='بداية البرنامج')
    date_to=fields.Date(required=True,string='نهاية البرنامج')
    objective=fields.Text(required=True,string='الأهداف والاستراتيجية')
    risk_basis=fields.Text(required=True,string='منهجية تقييم المخاطر والأولويات')
    exclusions=fields.Text(required=True,string='العمليات المستثناة ومبررات التغطية')
    prepared_by=fields.Many2one('res.users',default=lambda s:s.env.user,readonly=True,required=True,string='المعدّ')
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المعتمِد')
    approved_at=fields.Datetime(readonly=True,copy=False,string='وقت الاعتماد')
    engagement_ids=fields.One2many('mgmtsystem.audit','dmc_program_id',string='مهام التدقيق')
    state=fields.Selection([('draft','مسودة'),('approved','معتمد'),('done','مغلق')],required=True,default='draft',tracking=True,string='الحالة')
    engagements=fields.Integer(compute='_compute_coverage',string='المهام المخططة')
    completed=fields.Integer(compute='_compute_coverage',string='المهام الصادرة')
    coverage=fields.Float(compute='_compute_coverage',string='إنجاز الخطة (%)')
    universe_coverage=fields.Float(compute='_compute_coverage',string='تغطية المجالات (%)')
    @api.depends('engagement_ids','engagement_ids.state','engagement_ids.dmc_process_id')
    def _compute_coverage(self):
        universe=self.env['dmc.audit.process'].search_count([])
        for r in self:
            r.engagements=len(r.engagement_ids)
            r.completed=len(r.engagement_ids.filtered(lambda a:a.state=='done'))
            r.coverage=100*r.completed/r.engagements if r.engagements else 0
            r.universe_coverage=100*len(r.engagement_ids.dmc_process_id)/universe if universe else 0
    @api.constrains('date_from','date_to','company_id')
    def _check(self):
        for r in self:
            if r.company_id not in self.env.companies or r.date_to<r.date_from:
                raise ValidationError('الشركة أو فترة برنامج التدقيق غير صحيحة.')
    @api.model_create_multi
    def create(self, vals):
        guard_initial_defaults(self,vals,{"state":"draft","prepared_by":self.env.uid,"approved_by":False,"approved_at":False})
        if any(v.get('state','draft')!='draft' or 'approved_by' in v or 'approved_at' in v or ('prepared_by' in v and v['prepared_by']!=self.env.user.id) for v in vals):
            raise AccessError('لا يُنشأ برنامج معتمد مباشرة.')
        return super().create(vals)
    def write(self, vals):
        self.check_access('write'); lock(self)
        if {'prepared_by','approved_by','approved_at','state'}.intersection(vals):
            raise AccessError('استخدم أزرار اعتماد البرنامج وإغلاقه.')
        if any(r.state!='draft' for r in self):
            raise AccessError('البرنامج المعتمد محمي من التعديل.')
        return super().write(vals)
    def unlink(self):
        lock(self)
        if any(r.state!='draft' or r.engagement_ids for r in self):
            raise AccessError('لا يحذف برنامج معتمد أو مرتبط بمهام.')
        return super().unlink()
    def action_approve(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='draft' or not self.env.user.has_group(MANAGER) or self.prepared_by==self.env.user:
            raise AccessError('يتطلب اعتماد البرنامج مراجعًا مستقلاً مخولًا.')
        lock(self.engagement_ids)
        if not self.engagement_ids or any(not a.dmc_process_id or not a.dmc_scope or not a.dmc_objective or not a.dmc_criteria or not a.dmc_planned_end or not a.date or not a.auditor_user_ids or not a.dmc_reviewer_id for a in self.engagement_ids):
            raise ValidationError('استكمل المهمة أو المهام المخططة ونطاقها وأهدافها ومعاييرها والفريق قبل الاعتماد.')
        for a in self.engagement_ids:
            a._dmc_validate_plan()
            if (not a.line_ids or len(a.line_ids)!=len(a.line_ids.dmc_control_id) or
                    set(a.line_ids.dmc_control_id.ids)!=set(a.dmc_process_id.control_ids.filtered('active').ids)):
                raise ValidationError('استكمل برنامج الاختبارات الرقابية لكل مهمة قبل الاعتماد.')
        return super().write({'state':'approved','approved_by':self.env.user.id,'approved_at':fields.Datetime.now()})
    def action_close(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if not self.env.user.has_group(MANAGER) or self.state!='approved':
            raise AccessError('إغلاق البرنامج يتطلب الاعتماد وصلاحية مدير التدقيق.')
        if not self.engagement_ids or any(a.state!='done' for a in self.engagement_ids):
            raise ValidationError('توجد مهام لم يصدر تقريرها.')
        return super().write({'state':'done'})

class Audit(models.Model):
    _inherit='mgmtsystem.audit'
    dmc_program_id=fields.Many2one('dmc.audit.program',ondelete='restrict',index=True,string='برنامج التدقيق')
    dmc_process_id=fields.Many2one('dmc.audit.process',ondelete='restrict',index=True,string='العملية محل التدقيق')
    dmc_objective=fields.Text(string='أهداف المهمة')
    dmc_scope=fields.Text(string='نطاق التدقيق والفترة والعينات')
    dmc_criteria=fields.Text(string='معايير التدقيق والسياسات المعتمدة')
    dmc_likelihood=fields.Integer(default=1,string='احتمال الخطر (1–5)')
    dmc_impact=fields.Integer(default=1,string='أثر الخطر (1–5)')
    dmc_risk_score=fields.Integer(compute='_compute_risk',store=True,string='درجة الخطر')
    dmc_risk_level=fields.Selection(SEVERITY,compute='_compute_risk',store=True,string='مستوى الخطر')
    dmc_planned_end=fields.Date(string='نهاية العمل المخططة')
    dmc_reviewer_id=fields.Many2one('res.users',string='مراجع التقرير المستقل')
    dmc_stage=fields.Selection([('plan','التخطيط'),('fieldwork','العمل الميداني'),('review','مراجعة التقرير'),('issued','تم إصدار التقرير')],default='plan',copy=False,tracking=True,string='مرحلة المهمة')
    dmc_summary=fields.Text(string='الاستنتاج العام وحدود نطاق التدقيق')
    dmc_submitted_by=fields.Many2one('res.users',readonly=True,copy=False,string='مقدّم التقرير')
    dmc_issued_by=fields.Many2one('res.users',readonly=True,copy=False,string='معتمد التقرير')
    dmc_catalog_sync_needed=fields.Boolean(compute='_compute_catalog_sync_needed',string='تحديث برنامج الاختبارات مطلوب')
    dmc_progress=fields.Float(compute='_compute_progress',string='إنجاز الاختبارات (%)')
    dmc_open_findings=fields.Integer(compute='_compute_progress',string='ملاحظات لم تغلق')
    dmc_overdue_findings=fields.Integer(compute='_compute_progress',string='ملاحظات متأخرة')
    _dmc_protected={'dmc_stage','dmc_submitted_by','dmc_issued_by','state','closing_date'}
    _dmc_plan_fields={'name','dmc_program_id','dmc_process_id','dmc_objective','dmc_scope','dmc_criteria','dmc_likelihood','dmc_impact','dmc_planned_end','date','company_id','system_id','user_id','auditor_user_ids','auditee_user_ids','dmc_reviewer_id','dmc_planned_hours','dmc_independence_ref','dmc_conflict_check'}
    @api.depends('dmc_likelihood','dmc_impact')
    def _compute_risk(self):
        for a in self:
            score=a.dmc_likelihood*a.dmc_impact
            a.dmc_risk_score=score
            a.dmc_risk_level='critical' if score>=20 else 'high' if score>=12 else 'medium' if score>=6 else 'low'
    @api.depends('dmc_stage','dmc_program_id.state','dmc_process_id.control_ids.active','line_ids.dmc_control_id')
    def _compute_catalog_sync_needed(self):
        for a in self:
            a.dmc_catalog_sync_needed=bool(
                a.dmc_process_id and a.dmc_stage=='plan' and a.dmc_program_id.state=='draft'
                and a.dmc_process_id.control_ids.filtered('active')-a.line_ids.dmc_control_id)
    @api.depends('line_ids','line_ids.dmc_result','line_ids.dmc_finding_id.state','line_ids.dmc_due_date')
    def _compute_progress(self):
        today=fields.Date.context_today(self)
        for a in self:
            lines=a.line_ids.filtered('dmc_control_id')
            a.dmc_progress=100*len(lines.filtered(lambda l:l.dmc_result!='pending'))/len(lines) if lines else 0
            open_lines=lines.filtered(lambda l:l.dmc_finding_id and l.dmc_finding_id.state!='done')
            a.dmc_open_findings=len(open_lines)
            a.dmc_overdue_findings=len(open_lines.filtered(lambda l:l.dmc_due_date and l.dmc_due_date<today))
    @api.constrains('dmc_process_id','dmc_program_id','company_id','dmc_likelihood','dmc_impact','auditor_user_ids','auditee_user_ids','dmc_reviewer_id','date','dmc_planned_end')
    def _dmc_constraints(self):
        for a in self.filtered('dmc_process_id'):
            if not a.company_id or a.company_id not in self.env.companies:
                raise ValidationError('حدد شركة المهمة المصرح بها.')
            if not 1<=a.dmc_likelihood<=5 or not 1<=a.dmc_impact<=5:
                raise ValidationError('قيم الأثر والاحتمال من 1 إلى 5.')
            if a.dmc_program_id and a.dmc_program_id.company_id!=a.company_id:
                raise ValidationError('برنامج التدقيق يتبع شركة أخرى.')
            if a.auditor_user_ids & a.auditee_user_ids or a.dmc_reviewer_id in (a.auditor_user_ids|a.auditee_user_ids):
                raise ValidationError('لا يجوز للمدقق أو مراجع التقرير أن يدقق أو يراجع عمله.')
            if a.date and a.dmc_planned_end and a.dmc_planned_end<a.date.date():
                raise ValidationError('تاريخ نهاية المهمة يسبق بدايتها.')
    def _dmc_validate_plan(self):
        self.ensure_one(); self._dmc_constraints()
        people=self.auditor_user_ids|self.auditee_user_ids|self.dmc_reviewer_id|self.user_id
        if any(self.company_id not in u.company_ids for u in people):
            raise ValidationError('يجب أن ينتمي جميع المشاركين إلى شركة المهمة.')
        if self.dmc_process_id.dmc_sector not in self.company_id.dmc_active_sectors():
            raise ValidationError('فعّل قطاع النشاط في إعدادات الشركة قبل اعتماد المهمة.')
        if not all([self.dmc_program_id,self.dmc_process_id,self.dmc_objective,self.dmc_scope,self.dmc_criteria,self.date,self.dmc_planned_end,self.auditor_user_ids,self.auditee_user_ids,self.dmc_reviewer_id,self.user_id]):
            raise ValidationError('استكمل الخطة والمعايير والتواريخ والفريق والجهة والمسؤول.')
        if self.date.date()<self.dmc_program_id.date_from or self.dmc_planned_end>self.dmc_program_id.date_to:
            raise ValidationError('المهمة خارج فترة البرنامج.')
        if any(not u.with_user(u).has_group(AUDITOR) for u in self.auditor_user_ids) or not self.dmc_reviewer_id.with_user(self.dmc_reviewer_id).has_group(MANAGER):
            raise ValidationError('يجب أن يتمتع المدققون والمراجع بالصلاحيات المناسبة.')
    def _dmc_require_assigned(self):
        self.ensure_one();self.check_access('write')
        if self.env.user not in self.auditor_user_ids or not self.env.user.has_group(AUDITOR):
            raise AccessError('العمل الميداني يتطلب مدققًا معينًا للمهمة.')
    @api.model_create_multi
    def create(self, vals_list):
        defaults=self.default_get(['dmc_process_id','dmc_program_id',*self._dmc_protected])
        vals_list=[dict(defaults,**v) for v in vals_list]
        for vals in vals_list:
            if vals.get('dmc_process_id') or vals.get('dmc_program_id'):
                if vals.get('state','open')!='open' or vals.get('dmc_stage','plan')!='plan' or any(vals.get(x) for x in ['closing_date','dmc_submitted_by','dmc_issued_by']):
                    raise AccessError('لا يجوز إنشاء مهمة مصدرة مباشرة.')
                if vals.get('dmc_program_id') and not vals.get('dmc_process_id'):
                    raise ValidationError('حدد العملية محل التدقيق قبل ربط البرنامج.')
                if vals.get('dmc_program_id') and self.env['dmc.audit.program'].browse(vals['dmc_program_id']).state!='draft':
                    raise AccessError('لا تضف مهمة إلى برنامج سبق اعتماده.')
        return super().create(vals_list)

    def write(self,vals):
        self.check_access('write'); lock(self);self.check_access('write')
        controlled=self.filtered('dmc_process_id')
        effective_controlled=self.filtered(lambda a: bool(vals.get('dmc_process_id',a.dmc_process_id.id) or vals.get('dmc_program_id',a.dmc_program_id.id)))
        converting=effective_controlled-controlled
        if converting:
            if self._dmc_protected.intersection(vals) or any(a.state!='open' or a.dmc_stage!='plan' or a.closing_date or a.dmc_submitted_by or a.dmc_issued_by for a in converting):
                raise AccessError('التحويل إلى التدقيق المؤسسي يبدأ من خطة مفتوحة دون بيانات اعتماد سابقة.')
        if controlled and 'dmc_process_id' in vals and not vals['dmc_process_id']:
            raise AccessError('لا تزل ربط العملية من مهمة تدقيق مؤسسية.')
        if any(vals.get('dmc_program_id',a.dmc_program_id.id) and not vals.get('dmc_process_id',a.dmc_process_id.id) for a in self):
            raise ValidationError('حدد العملية محل التدقيق قبل ربط البرنامج.')
        if vals.get('dmc_process_id') or vals.get('dmc_program_id'):
            if any(a.state!='open' for a in self):
                raise AccessError('لا تحول مهمة تاريخية مغلقة إلى مهمة جديدة.')
            if vals.get('dmc_program_id') and self.env['dmc.audit.program'].browse(vals['dmc_program_id']).state!='draft':
                raise AccessError('لا تُعدّل عضوية برنامج معتمد.')
        if controlled:
            if self._dmc_protected.intersection(vals):
                raise AccessError('استخدم مراحل سير عمل التدقيق.')
            if any(a.dmc_stage in ['review','issued'] for a in controlled):
                raise AccessError('التقرير المقدم أو الصادر محمي.')
            if self._dmc_plan_fields.intersection(vals):
                if any(a.dmc_stage!='plan' or (a.dmc_program_id and a.dmc_program_id.state!='draft') for a in controlled):
                    raise AccessError('الخطة المعتمدة محمية.')
            elif any(a.dmc_stage=='fieldwork' for a in controlled):
                for a in controlled:a._dmc_require_assigned()
        return super().write(vals)
    def action_dmc_load(self):
        self.ensure_one(); self.check_access('write')
        if not self.dmc_process_id or not self.dmc_program_id:
            raise ValidationError('تحميل الاختبارات قبل اعتماد خطة البرنامج فقط.')
        # Match the approval lock order and recheck after acquiring locks.
        lock(self.dmc_program_id); lock(self)
        self.check_access('write')
        if self.dmc_stage!='plan' or self.dmc_program_id.state!='draft':
            raise ValidationError('تحميل الاختبارات قبل اعتماد خطة البرنامج فقط.')
        active=self.dmc_process_id.control_ids.filtered('active')
        existing=self.line_ids.dmc_control_id
        if len(self.line_ids)!=len(existing) or existing-active:
            raise ValidationError('تتضمن المسودة اختبارات مكررة أو غير نشطة؛ راجعها مع مدير التدقيق قبل التحديث.')
        missing=active-existing
        if not missing:
            raise ValidationError('تم تحميل الاختبارات مسبقًا.' if existing else 'العملية لا تحتوي على معايير اختبار نشطة.')
        values=[fields.Command.create({'name':c.name,'seq':c.sequence,'company_id':self.company_id.id,'dmc_control_id':c.id,'dmc_control_code':c.code,'dmc_expectation':c.expectation,'dmc_evidence_method':c.evidence,'dmc_reference':c.reference}) for c in missing]
        # Add new catalogue requirements only to a draft; never rewrite past evidence.
        return super(Audit,self).write({'line_ids':values})
    def action_dmc_start(self):
        self.ensure_one();self._dmc_require_assigned(); lock(self)
        self._dmc_validate_plan()
        if self.dmc_stage!='plan' or self.dmc_program_id.state!='approved' or not self.line_ids:
            raise ValidationError('اعتمد البرنامج وحمّل برنامج الاختبارات قبل العمل الميداني.')
        # The independently approved plan was checked against the active catalogue at
        # approval. Control library upgrades must not invalidate a frozen engagement.
        if (len(self.line_ids)!=len(self.line_ids.dmc_control_id) or
                any(l.dmc_control_id.process_id!=self.dmc_process_id for l in self.line_ids)):
            raise ValidationError('قائمة الاختبارات المعتمدة غير سليمة؛ راجع برنامج التدقيق.')
        return super(Audit,self).write({'dmc_stage':'fieldwork'})
    def action_dmc_submit(self):
        self.ensure_one();self._dmc_require_assigned();lock(self)
        if self.dmc_stage!='fieldwork' or not self.dmc_summary:
            raise ValidationError('وثق الاستنتاج العام قبل تقديم التقرير.')
        if not self.line_ids:raise ValidationError('لا يوجد برنامج اختبار.')
        for l in self.line_ids:l._dmc_validate_result()
        return super(Audit,self).write({'dmc_stage':'review','dmc_submitted_by':self.env.user.id})
    def _dmc_reviewer(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.dmc_stage!='review' or self.dmc_reviewer_id!=self.env.user or self.dmc_submitted_by==self.env.user or not self.env.user.has_group(MANAGER):
            raise AccessError('المراجع المستقل المعين وحده يصدر التقرير.')
    def action_dmc_return(self):
        self._dmc_reviewer()
        return super(Audit,self).write({'dmc_stage':'fieldwork','dmc_submitted_by':False})
    def button_close(self):
        controlled=self.filtered('dmc_process_id'); legacy=self-controlled
        for a in controlled:
            a._dmc_reviewer()
            for l in a.line_ids:l._dmc_validate_result()
            super(Audit,a).write({'dmc_stage':'issued','dmc_issued_by':self.env.user.id,'state':'done','closing_date':fields.Datetime.now()})
            a.message_post(body='تم إصدار تقرير التدقيق المستقل. تستمر متابعة الملاحظات والإجراءات التصحيحية عبر السجلات الأصلية.')
        if legacy:return super(Audit,legacy).button_close()
        return True

class VerificationLine(models.Model):
    _inherit='mgmtsystem.verification.line'
    dmc_control_id=fields.Many2one('dmc.audit.control',ondelete='restrict',string='معيار الرقابة')
    dmc_control_code=fields.Char(string='رمز الاختبار')
    dmc_expectation=fields.Text(string='المعيار المتوقع')
    dmc_evidence_method=fields.Text(string='طريقة الاختبار والأدلة المطلوبة')
    dmc_reference=fields.Char(string='مرجعية الاختبار')
    dmc_result=fields.Selection(RESULTS,default='pending',required=True,string='نتيجة الاختبار')
    dmc_population=fields.Integer(string='حجم مجتمع الاختبار')
    dmc_sample=fields.Integer(string='حجم العينة')
    dmc_evidence_ref=fields.Char(string='مرجع أوراق العمل والأدلة')
    dmc_evidence=fields.Binary(attachment=False,string='ملف الدليل (اختياري مع المرجع)')
    dmc_evidence_filename=fields.Char(string='اسم ملف الدليل')
    dmc_cause=fields.Text(string='السبب الجذري / السبب المحتمل')
    dmc_effect=fields.Text(string='الأثر والمخاطر')
    dmc_recommendation=fields.Text(string='التوصية')
    dmc_severity=fields.Selection(SEVERITY,string='أهمية الملاحظة')
    dmc_owner_id=fields.Many2one('res.users',string='مسؤول الإجراء التصحيحي')
    dmc_due_date=fields.Date(string='الموعد المستهدف للمعالجة')
    dmc_finding_id=fields.Many2one('mgmtsystem.nonconformity',readonly=True,copy=False,ondelete='restrict',string='حالة عدم المطابقة')
    dmc_finding_state=fields.Selection(related='dmc_finding_id.state',string='حالة المعالجة')
    _dmc_library_fields={'dmc_control_id','dmc_control_code','dmc_expectation','dmc_evidence_method','dmc_reference','name','company_id','audit_id','seq','procedure_id'}
    def _dmc_guard(self,vals=None,creating=False,unlinking=False):
        for a in self.audit_id.filtered('dmc_process_id'):
            a.check_access('write');lock(a)
            if a.dmc_stage=='plan' and a.dmc_program_id and a.dmc_program_id.state=='draft':
                if vals and (set(vals)-self._dmc_library_fields):
                    raise AccessError('نتيجة الاختبار تسجل بعد بدء العمل الميداني.')
            elif a.dmc_stage=='fieldwork':
                a._dmc_require_assigned()
                if creating or unlinking or (vals and self._dmc_library_fields.intersection(vals)):
                    raise AccessError('لا تغيّر نطاق الاختبارات أثناء العمل الميداني.')
            else:raise AccessError('اختبارات التقرير المعتمد أو المقدم محمية.')
    @api.model_create_multi
    def create(self,vals_list):
        defaults=self.default_get(['audit_id','dmc_control_id','dmc_finding_id','dmc_result','company_id'])
        vals_list=[dict(defaults,**v) for v in vals_list]
        parents=self.env['mgmtsystem.audit'].browse(sorted({v['audit_id'] for v in vals_list if v.get('audit_id')}))
        parents.check_access('write');lock(parents);parents.check_access('write')
        for v in vals_list:
            a=parents.filtered(lambda p:p.id==v.get('audit_id'))
            if a.dmc_process_id:
                if a.dmc_stage!='plan' or not a.dmc_program_id or a.dmc_program_id.state!='draft' or v.get('dmc_finding_id') or v.get('dmc_result','pending')!='pending':
                    raise AccessError('لا يجوز إضافة اختبار خارج خطة مسودة.')
                control=self.env['dmc.audit.control'].browse(v.get('dmc_control_id'))
                if not control or control.process_id!=a.dmc_process_id or a.company_id.id!=v.get('company_id',a.company_id.id):
                    raise ValidationError('الاختبار يجب أن ينتمي للعملية والشركة.')
        return super().create(vals_list)
    def write(self,vals):
        if 'audit_id' in vals:
            destination=self.env['mgmtsystem.audit'].browse(vals['audit_id']) if vals['audit_id'] else self.env['mgmtsystem.audit']
            parents=self.audit_id|destination
            parents.check_access('write');lock(parents);lock(self)
            if self.audit_id-parents or any(a.dmc_process_id for a in parents):
                raise AccessError('لا تغيّر ربط الاختبار بمهمة تدقيق مؤسسية.')
        if any(l.audit_id.dmc_process_id for l in self):
            if 'dmc_finding_id' in vals or 'audit_id' in vals:
                raise AccessError('لا تغيّر ربط الاختبار أو الملاحظة مباشرة.')
            self._dmc_guard(vals)
            if any(l.dmc_finding_id for l in self) and {'comments','dmc_result','dmc_severity','dmc_cause','dmc_effect','dmc_recommendation','dmc_owner_id','dmc_due_date'}.intersection(vals):
                raise AccessError('الملاحظة صدرت؛ عالجها في سجل عدم المطابقة المرتبط.')
            if 'dmc_result' in vals:
                vals=dict(vals,is_conformed=vals['dmc_result']=='pass')
            elif 'is_conformed' in vals:
                raise AccessError('حدد نتيجة الاختبار بدلاً من تغيير المطابقة مباشرة.')
        return super().write(vals)
    def unlink(self):
        self._dmc_guard(unlinking=True)
        return super().unlink()
    def _dmc_validate_result(self,require_finding=True):
        self.ensure_one()
        if not self.dmc_control_id or self.dmc_result=='pending' or not self.comments:
            raise ValidationError('استكمل نتيجة الاختبار وملاحظاته لكل بند.')
        if self.dmc_result=='na':
            if not self.dmc_evidence_ref:
                raise ValidationError('وثق أساس الحكم بعدم انطباق الاختبار.')
            return
        if not self.dmc_evidence_ref or self.dmc_sample<=0 or self.dmc_population<self.dmc_sample:
            raise ValidationError('وثّق مرجع الدليل وحجم العينة والمجتمع الصحيح.')
        if self.dmc_result in ['partial','fail']:
            if not all([self.dmc_cause,self.dmc_effect,self.dmc_recommendation,self.dmc_severity,self.dmc_owner_id,self.dmc_due_date]):
                raise ValidationError('وثّق السبب والأثر والأهمية والتوصية والمسؤول والموعد.')
            if self.audit_id.company_id not in self.dmc_owner_id.company_ids:
                raise ValidationError('مسؤول المعالجة يجب أن ينتمي إلى شركة المهمة.')
            if require_finding and not self.dmc_finding_id:
                raise ValidationError('أنشئ حالة عدم مطابقة مرتبطة لكل ملاحظة.')
    def action_dmc_finding(self):
        self.ensure_one();self.check_access('write');self._dmc_guard()
        if self.dmc_result not in ['partial','fail'] or self.dmc_finding_id or self.audit_id.dmc_stage!='fieldwork':
            raise ValidationError('الملاحظة تتطلب نتيجة قصور أو عدم مطابقة غير مرتبطة سابقًا.')
        self._dmc_validate_result(False)
        a=self.audit_id
        nc=self.env['mgmtsystem.nonconformity']._dmc_create_from_workpaper(self,{'name':self.dmc_control_code+' - '+self.name,'company_id':a.company_id.id,'partner_id':a.company_id.partner_id.id,'responsible_user_id':self.dmc_owner_id.id,'manager_user_id':a.dmc_reviewer_id.id,'origin_ids':[fields.Command.link(self.env.ref('dmc_trade_quality.audit_finding_origin').id)],'description':self.comments+'\nالسبب: '+self.dmc_cause+'\nالأثر: '+self.dmc_effect+'\nالتوصية: '+self.dmc_recommendation,'reference':a.reference,'res_model':a._name,'res_id':a.id,'audit_ids':[fields.Command.link(a.id)],'dmc_audit_due_date':self.dmc_due_date,'dmc_audit_severity':self.dmc_severity})
        super(VerificationLine,self).write({'dmc_finding_id':nc.id})
        super(Audit,a).write({'nonconformity_ids':[fields.Command.link(nc.id)]})
        return {'type':'ir.actions.act_window','name':'حالة عدم المطابقة','res_model':'mgmtsystem.nonconformity','res_id':nc.id,'view_mode':'form','target':'current'}

class AuditFinding(models.Model):
    _inherit='mgmtsystem.nonconformity'
    dmc_audit_due_date=fields.Date(string='موعد معالجة ملاحظة التدقيق',index=True,tracking=True)
    dmc_audit_severity=fields.Selection(SEVERITY,string='أهمية ملاحظة التدقيق',tracking=True,index=True)

    dmc_response_position=fields.Selection([('agree','موافق'),('disagree','معترض')],string='موقف الإدارة',tracking=True)
    dmc_management_response=fields.Text(string='رد الإدارة',tracking=True)
    dmc_response_by=fields.Many2one('res.users',readonly=True,copy=False,string='مسؤول الرد')
    dmc_response_at=fields.Datetime(readonly=True,copy=False,string='وقت الرد')
    dmc_retest_ref=fields.Text(tracking=True,string='أدلة إعادة الاختبار')
    dmc_retest_result=fields.Selection([('effective','فعال'),('ineffective','غير فعال')],tracking=True,string='نتيجة إعادة الاختبار')
    dmc_retested_by=fields.Many2one('res.users',readonly=True,copy=False,string='المراجع')
    dmc_retested_at=fields.Datetime(readonly=True,copy=False,string='تاريخ إعادة الاختبار')
    dmc_escalation_ref=fields.Char(tracking=True,string='مرجع رفع الخلاف للمجلس أو لجنة التدقيق')
    dmc_escalated_by=fields.Many2one('res.users',readonly=True,copy=False,string='موثق التصعيد')
    dmc_escalated_at=fields.Datetime(readonly=True,copy=False,string='تاريخ التصعيد')
    _dmc_response_protected={'dmc_response_by','dmc_response_at','dmc_retested_by','dmc_retested_at','dmc_escalated_by','dmc_escalated_at'}
    @api.model_create_multi
    def create(self, vals_list):
        guard_initial_defaults(self, vals_list, dict.fromkeys(self._dmc_response_protected|{'dmc_audit_due_date','dmc_audit_severity','dmc_response_position','dmc_management_response','dmc_retest_ref','dmc_retest_result','dmc_escalation_ref'},False))
        return super().create(vals_list)

    @api.model
    def _dmc_create_from_workpaper(self, line, vals):
        line.ensure_one(); line.check_access('write'); line._dmc_guard()
        if not line.audit_id.dmc_process_id or line.audit_id.dmc_stage!='fieldwork' or line.dmc_finding_id or line.dmc_result not in ('fail','partial'):
            raise ValidationError('إنشاء ملاحظة التدقيق من ورقة العمل المؤهلة فقط.')
        line._dmc_validate_result(False)
        ctx={k:v for k,v in self.env.context.items() if not k.startswith('default_') and k!='is_writing'}
        clean=self.with_context(ctx)
        draft=clean._default_stage()
        if not draft or draft.state!='draft':
            raise ValidationError('تهيئة مرحلة مسودة عدم المطابقة مطلوبة.')
        return super(AuditFinding,clean).create(dict(vals,stage_id=draft.id,dmc_audit_due_date=line.dmc_due_date,dmc_audit_severity=line.dmc_severity,closing_date=False,analysis=False,action_comments=False,evaluation_comments=False,immediate_action_id=False,action_ids=[fields.Command.clear()],cause_ids=[fields.Command.clear()]))

    def write(self, vals):
        self.check_access('write'); lock(self)
        audit=self.filtered('dmc_audit_due_date')
        if {'dmc_audit_due_date','dmc_audit_severity'}.intersection(vals):
            raise AccessError('تُنشأ ملاحظات التدقيق من ورقة العمل المرتبطة.')
        if self._dmc_response_protected.intersection(vals):
            raise AccessError('توثيق الرد وإعادة الاختبار والتصعيد يتم من سير العمل.')
        if audit:
            for r in audit:
                if {'dmc_response_position','dmc_management_response'}.intersection(vals) and (self.env.user!=r.responsible_user_id or r.dmc_response_by or r.state in ('done','cancel')):
                    raise AccessError('رد الإدارة من مسؤول المعالجة قبل تثبيته فقط.')
                if {'dmc_retest_ref','dmc_retest_result'}.intersection(vals) and (self.env.user!=r.manager_user_id or not self.env.user.has_group(AUDITOR) or self.env.user==r.responsible_user_id or r.dmc_retested_by or r.state in ('done','cancel')):
                    raise AccessError('إعادة الاختبار من المراجع المستقل المعين فقط.')
                if 'dmc_escalation_ref' in vals and (not self.env.user.has_group(MANAGER) or self.env.user==r.responsible_user_id or r.dmc_escalated_by or r.state in ('done','cancel')):
                    raise AccessError('توثيق التصعيد من مدير التدقيق المستقل فقط.')
        protected={'name','description','reference','audit_ids','company_id','res_model','res_id','responsible_user_id','manager_user_id','state','ref','origin_ids'}
        if audit and protected.intersection(vals):
            raise AccessError('الملاحظة الصادرة محمية.')
        if audit and 'closing_date' in vals:
            if self.env.context.get('dmc_audit_close_token') is not _AUDIT_NC_CLOSE_TOKEN or set(vals)!={'closing_date'}:
                raise AccessError('تاريخ الإغلاق ينشأ من سير عمل التحقق ولا يعدل يدويًا.')
        if audit and any(n.state=='done' for n in audit) and {'stage_id','analysis','action_ids','immediate_action_id','action_comments','evaluation_comments','cause_ids','severity_id'}.intersection(vals):
            raise AccessError('تاريخ الملاحظة المغلقة وأدلة التحقق محمية؛ سجل متابعة جديدة للتصحيح.')
        if audit and 'stage_id' in vals:
            stage=self.env['mgmtsystem.nonconformity.stage'].browse(vals['stage_id'])
            if stage.state=='done':
                for nc in audit:
                    if not self.env.user.has_group(AUDITOR) or self.env.user==nc.responsible_user_id or not nc.analysis or not nc.action_ids or not nc.evaluation_comments or not nc.dmc_response_by or not nc.dmc_retested_by or nc.dmc_retest_result!='effective' or (nc.dmc_response_position=='disagree' and not nc.dmc_escalated_by):
                        raise ValidationError('إغلاق ملاحظة التدقيق يتطلب تحققًا مستقلاً وتحليل السبب وإجراءات التصحيح وأدلة الفعالية.')
            return super(AuditFinding,self.with_context(is_writing=False,dmc_audit_close_token=_AUDIT_NC_CLOSE_TOKEN)).write(vals)
        return super().write(vals)

    def _dmc_require_open(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if not self.dmc_audit_due_date or self.state in ('done','cancel'):
            raise AccessError('تتطلب العملية ملاحظة تدقيق مفتوحة.')
    def action_dmc_submit_management_response(self):
        self._dmc_require_open()
        if self.env.user!=self.responsible_user_id or self.dmc_response_by or not self.dmc_response_position or not self.dmc_management_response:
            raise ValidationError('مسؤول المعالجة يوثق موقفه ورد الإدارة مرة واحدة.')
        return super(AuditFinding,self).write({'dmc_response_by':self.env.uid,'dmc_response_at':fields.Datetime.now()})
    def action_dmc_confirm_escalation(self):
        self._dmc_require_open()
        if not self.env.user.has_group(MANAGER) or self.env.user==self.responsible_user_id or not self.dmc_response_by or not self.dmc_escalation_ref or self.dmc_escalated_by:
            raise AccessError('يتطلب توثيق التصعيد مدير تدقيق مستقلاً ودليل الرفع.')
        return super(AuditFinding,self).write({'dmc_escalated_by':self.env.uid,'dmc_escalated_at':fields.Datetime.now()})
    def action_dmc_confirm_retest(self):
        self._dmc_require_open()
        if not self.env.user.has_group(AUDITOR) or self.env.user!=self.manager_user_id or self.env.user==self.responsible_user_id or not self.dmc_response_by or not self.dmc_retest_ref or not self.dmc_retest_result or self.dmc_retested_by:
            raise ValidationError('المراجع المعين المستقل يوثق إعادة الاختبار بعد رد الإدارة.')
        if self.dmc_response_position=='disagree' and not self.dmc_escalated_by: raise ValidationError('وثق تصعيد الخلاف قبل إعادة الاختبار.')
        return super(AuditFinding,self).write({'dmc_retested_by':self.env.uid,'dmc_retested_at':fields.Datetime.now()})
    def action_dmc_retry_retest(self):
        self._dmc_require_open()
        if self.env.user!=self.manager_user_id or not self.env.user.has_group(AUDITOR) or self.env.user==self.responsible_user_id or not self.dmc_retested_by or self.dmc_retest_result!='ineffective': raise AccessError('إعادة الاختبار بعد نتيجة غير فعالة وبواسطة المراجع المستقل فقط.')
        self.message_post(body='إعادة اختبار بعد نتيجة غير فعالة؛ تاريخ الاختبار السابق: %s. المرجع: %s' % (self.dmc_retested_at,self.dmc_retest_ref))
        return super(AuditFinding,self).write({'dmc_retested_by':False,'dmc_retested_at':False,'dmc_retest_ref':False,'dmc_retest_result':False})

# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
import hashlib
import json
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from .audit import MANAGER, lock, guard_initial_defaults

OFFICER = 'dmc_trade_quality.group_dmc_risk_officer'
REVIEWER = 'dmc_trade_quality.group_dmc_risk_reviewer'
COMMITTEE = 'dmc_trade_quality.group_dmc_risk_committee'
CATEGORY = [
    ('credit','ائتماني'), ('market','سوقي وتسعير'), ('liquidity','سيولة وتحصيل'),
    ('inventory','مخزون وأصول'), ('people','موارد بشرية'), ('environment','بيئي واستدامة'),
    ('safety','صحة وسلامة'), ('compliance','امتثال وقانوني'), ('technology','تقني وأمن معلومات'),
    ('operations','تشغيلي'), ('strategic','استراتيجي'), ('other','أخرى'),
]

class ERMCompany(models.Model):
    _inherit = 'res.company'
    dmc_erm_enforce_appetite = fields.Boolean(string='إلزام سياسة شهية مخاطر معتمدة',
        help='فعّل بعد اعتماد الحدود الكمية لكل فئة. لا يغير التقييمات التاريخية.')
    def write(self, vals):
        if 'dmc_erm_enforce_appetite' in vals and not (
            self.env.user.has_group('base.group_system') or self.env.user.has_group(COMMITTEE)
        ):
            raise AccessError('إلزام السياسة يتطلب صلاحية لجنة المخاطر أو مدير النظام.')
        return super().write(vals)

class ERMSettings(models.TransientModel):
    _inherit = 'res.config.settings'
    dmc_erm_enforce_appetite = fields.Boolean(related='company_id.dmc_erm_enforce_appetite', readonly=False)

class ERMRecord(models.AbstractModel):
    _name = 'dmc.erm.record.mixin'
    _description = 'مسار الاعتماد المستقل لسجلات المخاطر'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _erm_approval_group = REVIEWER
    name = fields.Char(required=True, tracking=True, string='العنوان')
    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company,
        index=True, tracking=True, string='الشركة')
    owner_id = fields.Many2one('res.users', required=True, default=lambda s:s.env.user,
        tracking=True, string='المسؤول')
    state = fields.Selection([('draft','مسودة'), ('review','للمراجعة'), ('approved','معتمد')],
        required=True, default='draft', tracking=True, index=True, copy=False, string='الحالة')
    evidence_ref = fields.Text(string='مرجع الدليل والقرار')
    submitted_by = fields.Many2one('res.users', readonly=True, copy=False, string='المقدم')
    approved_by = fields.Many2one('res.users', readonly=True, copy=False, string='المراجع المعتمد')
    approved_at = fields.Datetime(readonly=True, copy=False, string='وقت الاعتماد')
    @api.constrains('company_id','owner_id')
    def _check_owner(self):
        for r in self:
            if r.company_id not in self.env.companies or r.company_id not in r.owner_id.company_ids:
                raise AccessError('الشركة والمسؤول غير متطابقين أو خارج الصلاحية.')
    @api.model_create_multi
    def create(self, vals_list):
        hidden = {'state','submitted_by','approved_by','approved_at','create_uid','create_date'}
        guard_initial_defaults(self, vals_list, dict.fromkeys(hidden-{'state'},False)|{'state':'draft'})
        if any((hidden-{'state'}).intersection(v) or v.get('state','draft')!='draft' for v in vals_list):
            raise AccessError('لا يجوز إدخال سجل مراجع أو تزوير بيانات اعتماده.')
        return super().create(vals_list)
    def write(self, vals):
        self.check_access('write')
        lock(self)
        if {'state','submitted_by','approved_by','approved_at','create_uid','create_date'}.intersection(vals) or any(r.state!='draft' for r in self):
            raise AccessError('السجل محمي؛ استخدم مسار المراجعة.')
        return super().write(vals)
    def unlink(self):
        self.check_access('unlink')
        lock(self)
        if any(r.state!='draft' for r in self):
            raise AccessError('لا يحذف سجل مقدم أو معتمد.')
        return super().unlink()
    def _erm_validate(self):
        self.ensure_one()
        if not self.evidence_ref or not self.evidence_ref.strip():
            raise ValidationError('أرفق مرجع دليل موثقًا.')
    def _erm_reviewer(self):
        group = self._erm_approval_group
        return self.env.user.has_group(group) or (group == REVIEWER and self.env.user.has_group(MANAGER))
    def action_submit(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='draft':
            raise AccessError('لا يقدم إلا سجل مسودة.')
        self._erm_validate()
        return super().write({'state':'review','submitted_by':self.env.uid})
    def _erm_approval_vals(self):
        return {}
    def action_approve(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='review' or not self._erm_reviewer() or self.env.user in (self.owner_id|self.create_uid|self.submitted_by):
            raise AccessError('يلزم مراجع مخوّل ومستقل عن المالك والمعد والمقدم.')
        self._erm_validate()
        return super().write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()}|self._erm_approval_vals())
    def action_return(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='review' or not self._erm_reviewer():
            raise AccessError('يرجع المراجع المخول السجل المقدم فقط.')
        return super().write({'state':'draft','submitted_by':False})

class ERMAppetite(models.Model):
    _name = 'dmc.erm.appetite'
    _description = 'سياسة شهية المخاطر'
    _inherit = ['dmc.erm.record.mixin']
    _erm_approval_group = COMMITTEE
    _order = 'date_from desc,id desc'
    category = fields.Selection(CATEGORY, required=True, index=True, string='الفئة')
    version = fields.Char(required=True, string='إصدار السياسة')
    objective = fields.Text(required=True, string='الهدف الاستراتيجي وحدود القرار')
    warning_score = fields.Integer(required=True, string='درجة التنبيه')
    maximum_score = fields.Integer(required=True, string='أقصى خطر متبق مقبول')
    date_from = fields.Date(required=True, string='سريان من')
    date_to = fields.Date(required=True, string='سريان إلى')
    _unique_version = models.Constraint('UNIQUE(company_id,category,version)', 'الإصدار موجود لهذه الفئة والشركة.')
    def _erm_validate(self):
        super()._erm_validate()
        if not 1<=self.warning_score<=self.maximum_score<=25 or self.date_from>self.date_to:
            raise ValidationError('حدود الدرجات (1–25) والفترة غير صحيحة.')
        lock(self.company_id)
        # A policy approver can see all policies of this company.
        if self.search_count([('id','!=',self.id),('company_id','=',self.company_id.id),
            ('category','=',self.category),('state','=','approved'),('date_from','<=',self.date_to),('date_to','>=',self.date_from)]):
            raise ValidationError('سياسة معتمدة أخرى تتداخل في هذا النطاق؛ اختر فترة لا تتداخل.')

class ERMRisk(models.Model):
    _inherit = 'dmc.audit.risk'
    dmc_erm_appetite_id = fields.Many2one('dmc.erm.appetite', ondelete='restrict', copy=False,
        tracking=True, string='سياسة شهية المخاطر المعتمدة')
    dmc_erm_appetite_status = fields.Selection([('unconfigured','لا سياسة موثقة'),('within','ضمن الشهية'),
        ('warning','حد التنبيه'),('above','تجاوز الشهية')], compute='_compute_erm_appetite_status',
        compute_sudo=False, string='حالة حد التقبل')
    dmc_erm_treatment_ids = fields.One2many('dmc.erm.treatment','risk_id',copy=False,string='إجراءات المعالجة')
    @api.depends('dmc_erm_appetite_id','dmc_erm_appetite_id.maximum_score','dmc_erm_appetite_id.warning_score','residual_score')
    def _compute_erm_appetite_status(self):
        for r in self:
            p=r.dmc_erm_appetite_id
            r.dmc_erm_appetite_status=('unconfigured' if not p else 'above' if r.residual_score>p.maximum_score else
                'warning' if r.residual_score>=p.warning_score else 'within')
    @api.constrains('company_id','owner_id','dmc_erm_appetite_id','dmc_risk_category')
    def _erm_risk_consistency(self):
        for r in self:
            if r.company_id not in r.owner_id.company_ids:
                raise AccessError('مالك الخطر غير مخول في الشركة.')
            p=r.dmc_erm_appetite_id
            if p and (p.company_id!=r.company_id or p.category!=r.dmc_risk_category):
                raise ValidationError('سياسة الشهية يجب أن تخص نفس الشركة وفئة الخطر.')
    def _erm_fingerprint(self):
        self.ensure_one()
        values=[self.company_id.id,self.process_id.id,self.dmc_risk_category,self.owner_id.id,self.risk_event,
            self.appetite,self.inherent_likelihood,self.inherent_impact,self.residual_likelihood,self.residual_impact,
            self.response,self.response_plan,str(self.review_due),self.dmc_risk_evidence,self.dmc_risk_indicator,
            self.dmc_risk_partner_id.id,self.dmc_risk_product_id.id,self.dmc_risk_department_id.id,
            self.dmc_environment_aspect,self.dmc_environment_obligation,
            [(c.id,c.control_id.id,c.owner_id.id,c.control_description,c.design,c.effectiveness,
                c.workpaper_id.id,c.evidence_ref) for c in self.control_ids.sorted('id')]]
        return hashlib.sha256(json.dumps(values,ensure_ascii=False).encode()).hexdigest()
    def action_approve(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        # A lower residual score cannot rely solely on failed, partial or untested controls.
        if self.residual_score<self.inherent_score and not any(c.effectiveness=='effective' for c in self.control_ids):
            raise ValidationError('لا تخفض الخطر المتبقي دون ضابط واحد على الأقل مثبت الفعالية.')
        p=self.dmc_erm_appetite_id; today=fields.Date.context_today(self)
        if not p and self.company_id.dmc_erm_enforce_appetite:
            raise ValidationError('اختر سياسة شهية معتمدة للفئة قبل اعتماد تقييم الخطر.')
        if p:
            if p.state!='approved' or not p.date_from<=today<=p.date_to or p.company_id!=self.company_id or p.category!=self.dmc_risk_category:
                raise ValidationError('السياسة ليست سارية ومعتمدة لنفس الشركة والفئة.')
            if self.residual_score>p.maximum_score:
                exception=self.env['dmc.erm.exception'].search([
                    ('risk_id','=',self.id),('policy_id','=',p.id),('state','=','approved'),
                    ('accepted_score','=',self.residual_score),('risk_owner_id','=',self.owner_id.id),
                    ('risk_fingerprint','=',self._erm_fingerprint()),
                    ('expiry','>=',today),('approved_by','!=',self.env.uid)], limit=1)
                if not exception or exception.approved_by in (self.owner_id|self.create_uid):
                    raise ValidationError('تجاوز الشهية يتطلب قرار لجنة مستقل وساري ومطابق للتقييم؛ ثم مراجع مستقل آخر.')
        return super().action_approve()

class ERMException(models.Model):
    _name = 'dmc.erm.exception'
    _description = 'استثناء شهية المخاطر'
    _inherit = ['dmc.erm.record.mixin']
    _erm_approval_group = COMMITTEE
    risk_id = fields.Many2one('dmc.audit.risk', required=True, ondelete='restrict', string='تقييم الخطر')
    policy_id = fields.Many2one('dmc.erm.appetite', required=True, ondelete='restrict', string='السياسة')
    accepted_score = fields.Integer(required=True, string='الدرجة المطلوب قبولها')
    risk_owner_id = fields.Many2one('res.users', required=True, string='مالك التقييم عند القرار')
    risk_fingerprint = fields.Char(readonly=True,copy=False,string='بصمة التقييم عند اعتماد اللجنة')
    @api.model_create_multi
    def create(self, vals_list):
        guard_initial_defaults(self,vals_list,{'risk_fingerprint':False})
        if any('risk_fingerprint' in v for v in vals_list): raise AccessError('بصمة الاستثناء تنتج عند الاعتماد فقط.')
        return super().create(vals_list)
    def write(self,vals):
        if 'risk_fingerprint' in vals:raise AccessError('بصمة الاستثناء محمية.')
        return super().write(vals)
    def _erm_approval_vals(self):
        return {'risk_fingerprint': self.risk_id._erm_fingerprint()}
    expiry = fields.Date(required=True, string='نهاية الاستثناء')
    rationale = fields.Text(required=True,string='مبررات القبول وضوابط المتابعة')
    def _erm_validate(self):
        super()._erm_validate()
        r=self.risk_id; p=self.policy_id
        lock(r)
        today=fields.Date.context_today(self)
        if r.state!='draft' or r.company_id!=self.company_id or p.company_id!=self.company_id or p!=r.dmc_erm_appetite_id or p.state!='approved':
            raise ValidationError('الاستثناء يتطلب تقييم مسودة وسياسة معتمدة من الشركة نفسها.')
        if p.category!=r.dmc_risk_category or not p.date_from<=today<=p.date_to or not today<=self.expiry<=p.date_to:
            raise ValidationError('مدة الاستثناء والفئة يجب أن تكونا داخل مدة السياسة.')
        if self.accepted_score!=r.residual_score or self.accepted_score<=p.maximum_score or self.risk_owner_id!=r.owner_id:
            raise ValidationError('الدرجة والمالك يجب أن يطابقا تقييمًا يتجاوز الشهية.')
        if self.state=='review' and self.env.user in (r.owner_id|r.create_uid):
            raise AccessError('عضو اللجنة مستقل عن معد التقييم ومالك الخطر.')

class ERMTreatment(models.Model):
    _name = 'dmc.erm.treatment'
    _description = 'خطة معالجة خطر والتحقق من الفعالية'
    _inherit = ['dmc.erm.record.mixin']
    _order = 'date_due,id'
    risk_id = fields.Many2one('dmc.audit.risk', required=True, ondelete='restrict', string='الخطر')
    date_due = fields.Date(required=True, index=True, string='الموعد')
    action_plan = fields.Text(required=True, string='الإجراء ومعيار نجاحه')
    target_score = fields.Integer(required=True, string='الدرجة المستهدفة')
    currency_id=fields.Many2one(related='company_id.currency_id')
    estimated_cost=fields.Monetary(string='الكلفة المتوقعة')
    effective_date = fields.Date(string='تاريخ التنفيذ')
    outcome = fields.Selection([('effective','فعالة'),('partial','فعالة جزئياً'),('ineffective','غير فعالة')],
        string='نتيجة اختبار المعالجة')
    effectiveness_notes = fields.Text(string='اختبار الفعالية والنتائج')
    overdue = fields.Boolean(compute='_compute_overdue',string='إجراء متأخر')
    @api.depends('date_due','state')
    def _compute_overdue(self):
        today=fields.Date.context_today(self)
        for r in self: r.overdue=bool(r.date_due and r.date_due<today and r.state!='approved')
    @api.constrains('company_id','risk_id','target_score','estimated_cost')
    def _check_treatment(self):
        for r in self:
            if r.risk_id.company_id!=r.company_id or not 1<=r.target_score<=25 or r.estimated_cost<0:
                raise ValidationError('شركة الخطر أو الدرجة المستهدفة أو الكلفة غير صحيحة.')
    def _erm_validate(self):
        super()._erm_validate()
        if self.risk_id.state!='approved' or not self.effective_date or self.effective_date>fields.Date.context_today(self) or not self.outcome or not self.effectiveness_notes:
            raise ValidationError('يلزم خطر معتمد وتنفيذ موثق واختبار فعالية قبل اعتماد نتيجة المعالجة.')
        # Approval validates the reported result, not a lower residual score.
        # Re-assess the risk independently based on the verified evidence.

class ERMKRI(models.Model):
    _name='dmc.erm.kri'
    _description='مؤشر مخاطر كمي'
    _inherit=['dmc.erm.record.mixin']
    risk_id=fields.Many2one('dmc.audit.risk',required=True,ondelete='restrict',string='الخطر')
    code=fields.Char(required=True,index=True,string='رمز المؤشر / الإصدار')
    source_definition=fields.Text(required=True,string='المصدر، المنهج، ووحدة القياس')
    unit=fields.Char(required=True,string='وحدة القياس')
    direction=fields.Selection([('higher','القيمة الأعلى أشد'),('lower','القيمة الأقل أشد')],required=True,string='اتجاه الحد')
    warning=fields.Float(required=True,string='حد الإنذار')
    critical=fields.Float(required=True,string='حد التصعيد')
    frequency_days=fields.Integer(required=True,default=30,string='دورية القياس بالأيام')
    first_due=fields.Date(required=True,string='أول موعد قياس')
    reading_ids=fields.One2many('dmc.erm.kri.reading','kri_id',string='القراءات')
    last_reading_id=fields.Many2one('dmc.erm.kri.reading',compute='_compute_reading',compute_sudo=False,string='آخر قراءة معتمدة')
    next_due=fields.Date(compute='_compute_reading',compute_sudo=False,string='موعد القياس التالي')
    monitoring_status=fields.Selection([('unavailable','لم يقس بعد'),('normal','ضمن الحدود'),('warning','إنذار'),('critical','تصعيد')],
        compute='_compute_reading',compute_sudo=False,string='آخر حالة')
    overdue=fields.Boolean(compute='_compute_reading',compute_sudo=False,string='قياس متأخر')
    _unique_code=models.Constraint('UNIQUE(company_id,code)','رمز المؤشر وإصداره موجودان.')
    @api.depends('reading_ids.state','reading_ids.reading_date','reading_ids.result','frequency_days','first_due')
    def _compute_reading(self):
        today=fields.Date.context_today(self)
        for r in self:
            last=r.reading_ids.filtered(lambda x:x.state=='approved').sorted(lambda x:(x.reading_date,x.id),reverse=True)[:1]
            next_due=fields.Date.add(last.reading_date,days=r.frequency_days) if last and r.frequency_days else r.first_due
            r.last_reading_id=last
            r.next_due=next_due
            r.monitoring_status=last.result if last else 'unavailable'
            r.overdue=bool(next_due and next_due<today)
    def _erm_validate(self):
        super()._erm_validate()
        if self.risk_id.company_id!=self.company_id or self.risk_id.state!='approved':
            raise ValidationError('المؤشر يخص خطرًا معتمدًا من الشركة نفسها.')
        if not 1<=self.frequency_days<=366 or (self.direction=='higher' and self.warning>=self.critical) or (self.direction=='lower' and self.warning<=self.critical):
            raise ValidationError('حدد دورية صحيحة وحدي إنذار وتصعيد متمايزين وفق الاتجاه.')

class ERMKRIReading(models.Model):
    _name='dmc.erm.kri.reading'
    _description='قياس مخاطر موثق ومعتمد'
    _inherit=['dmc.erm.record.mixin']
    _order='reading_date desc,id desc'
    kri_id=fields.Many2one('dmc.erm.kri',required=True,ondelete='restrict',string='المؤشر وإصداره')
    reading_date=fields.Date(required=True,index=True,string='تاريخ القياس')
    measured_value=fields.Float(required=True,string='القيمة المقاسة')
    method=fields.Text(required=True,string='مجتمع القياس وطريقة الحصول على القيمة')
    result=fields.Selection([('normal','ضمن الحدود'),('warning','إنذار'),('critical','تصعيد')],
        compute='_compute_result',store=True,string='الحالة وفق الحدود المعتمدة')
    response=fields.Text(string='الاستجابة والتصعيد عند تجاوز الحد')
    action_owner_id=fields.Many2one('res.users',string='مسؤول الاستجابة')
    action_due=fields.Date(string='موعد الاستجابة')
    _unique_date=models.Constraint('UNIQUE(kri_id,reading_date)','قراءة المؤشر لهذا اليوم موجودة بالفعل.')
    @api.depends('kri_id.direction','kri_id.warning','kri_id.critical','measured_value')
    def _compute_result(self):
        for r in self:
            k=r.kri_id; v=r.measured_value
            r.result=('critical' if v>=k.critical else 'warning' if v>=k.warning else 'normal') if k.direction=='higher' else (
                'critical' if v<=k.critical else 'warning' if v<=k.warning else 'normal')
    def _erm_validate(self):
        super()._erm_validate()
        if self.kri_id.company_id!=self.company_id or self.kri_id.state!='approved' or self.owner_id!=self.kri_id.owner_id or self.reading_date>fields.Date.context_today(self):
            raise ValidationError('يلزم مؤشر معتمد من نفس الشركة وقياس غير مستقبلي.')
        if self.result!='normal' and (not self.response or not self.action_owner_id or not self.action_due):
            raise ValidationError('تجاوز الحد يلزم استجابة ومسؤولًا وموعد تصعيد.')
        if self.action_owner_id and self.company_id not in self.action_owner_id.company_ids:
            raise AccessError('مسؤول الاستجابة غير مخول في الشركة.')

class ERMObligation(models.Model):
    _name='dmc.erm.obligation'
    _description='سجل المتطلبات التنظيمية والتعاقدية'
    _inherit=['dmc.erm.record.mixin']
    _order='first_due,id'
    code=fields.Char(required=True,index=True,string='رمز المتطلب وإصداره')
    category=fields.Selection([('legal','قانوني وتنظيمي'),('contract','تعاقدي'),('internal','سياسة داخلية'),
        ('environment','بيئة'),('safety','سلامة'),('privacy','خصوصية وأمن المعلومات')],required=True,string='النوع')
    authority=fields.Char(required=True,string='الجهة أو مرجع الالتزام')
    requirement=fields.Text(required=True,string='المتطلب ومعيار التحقق')
    scope=fields.Text(required=True,string='النطاق والتطبيق')
    process_id=fields.Many2one('dmc.audit.process',required=True,string='العملية')
    first_due=fields.Date(required=True,string='الاستحقاق الأول')
    frequency_days=fields.Integer(required=True,default=365,string='دورية التحقق بالأيام')
    check_ids=fields.One2many('dmc.erm.compliance.check','obligation_id',string='نتائج التحقق')
    latest_result=fields.Selection([('unverified','غير متحقق'),('compliant','ملتزم'),('partial','التزام جزئي'),
        ('noncompliant','غير ملتزم')],compute='_compute_check',compute_sudo=False,string='آخر نتيجة معتمدة')
    next_due=fields.Date(compute='_compute_check',compute_sudo=False,string='الاستحقاق التالي')
    overdue=fields.Boolean(compute='_compute_check',compute_sudo=False,string='تحقق متأخر')
    _unique_code=models.Constraint('UNIQUE(company_id,code)','رمز الالتزام وإصداره موجودان.')
    @api.depends('check_ids.state','check_ids.check_date','check_ids.result','first_due','frequency_days')
    def _compute_check(self):
        today=fields.Date.context_today(self)
        for r in self:
            last=r.check_ids.filtered(lambda x:x.state=='approved').sorted(lambda x:(x.check_date,x.id),reverse=True)[:1]
            nxt=fields.Date.add(last.check_date,days=r.frequency_days) if last and r.frequency_days else r.first_due
            r.latest_result=last.result if last else 'unverified'; r.next_due=nxt
            r.overdue=bool(nxt and nxt<today)
    def _erm_validate(self):
        super()._erm_validate()
        if not 1<=self.frequency_days<=3660:raise ValidationError('حدد دورية تحقق بين يوم وعشر سنوات.')
        if self.process_id.dmc_sector not in self.company_id.dmc_active_sectors():
            raise ValidationError('عملية المتطلب ليست من قطاعات الشركة المفعلة.')

class ERMComplianceCheck(models.Model):
    _name='dmc.erm.compliance.check'
    _description='تحقق الالتزام وإجراء المعالجة'
    _inherit=['dmc.erm.record.mixin']
    _order='check_date desc,id desc'
    obligation_id=fields.Many2one('dmc.erm.obligation',required=True,ondelete='restrict',string='المتطلب')
    check_date=fields.Date(required=True,index=True,string='تاريخ التحقق')
    result=fields.Selection([('compliant','ملتزم'),('partial','التزام جزئي'),('noncompliant','غير ملتزم')],required=True,string='النتيجة')
    findings=fields.Text(required=True,string='نتائج الفحص والأدلة')
    treatment_id=fields.Many2one('dmc.erm.treatment',ondelete='restrict',string='إجراء معالجة موثق')
    regulator_notice_ref=fields.Char(string='مرجع الإخطار التنظيمي إن لزم')
    _unique_date=models.Constraint('UNIQUE(obligation_id,check_date)','سبق تسجيل تحقق لهذا المتطلب والتاريخ.')
    def _erm_validate(self):
        super()._erm_validate()
        if self.obligation_id.company_id!=self.company_id or self.obligation_id.state!='approved' or self.owner_id!=self.obligation_id.owner_id or self.check_date>fields.Date.context_today(self):
            raise ValidationError('المتطلب وتاريخ التحقق غير صالحين.')
        if self.result!='compliant' and not self.treatment_id:
            raise ValidationError('نتيجة قصور تتطلب إجراء معالجة مستقل مرتبطًا بسجل المخاطر.')
        if self.treatment_id and self.treatment_id.company_id!=self.company_id:
            raise ValidationError('إجراء المعالجة ليس من الشركة نفسها.')

class ERMIncident(models.Model):
    _name='dmc.erm.incident'
    _description='حادث مخاطر أو خسارة أو واقعة وشيكة'
    _inherit=['dmc.erm.record.mixin']
    _order='incident_date desc,id desc'
    risk_id=fields.Many2one('dmc.audit.risk',ondelete='restrict',string='الخطر المرتبط')
    category=fields.Selection(CATEGORY,required=True,string='فئة الحادث')
    incident_type=fields.Selection([('incident','حادث'),('loss','خسارة'),('near_miss','واقعة وشيكة')],required=True,string='نوع الحدث')
    incident_date=fields.Date(required=True,index=True,string='تاريخ الحدث')
    severity=fields.Selection([('low','منخفض'),('medium','متوسط'),('high','مرتفع'),('critical','حرج')],required=True,string='الشدة الفعلية')
    description=fields.Text(required=True,string='وصف الواقعة وأثرها')
    containment=fields.Text(required=True,string='إجراءات الاحتواء')
    root_cause=fields.Text(required=True,string='التحليل الجذري')
    has_loss=fields.Boolean(string='قيمة خسارة موثقة')
    currency_id=fields.Many2one(related='company_id.currency_id')
    loss_amount=fields.Monetary(string='الخسارة الموثقة (لا ترحل محاسبيًا)')
    treatment_id=fields.Many2one('dmc.erm.treatment',ondelete='restrict',string='إجراء تصحيح مرتبط')
    def _erm_validate(self):
        super()._erm_validate()
        if self.incident_date>fields.Date.context_today(self) or self.loss_amount<0 or (self.loss_amount and not self.has_loss):
            raise ValidationError('تاريخ الحادث وقيمة الخسارة يجب أن يكونا موثقين وصحيحين.')
        if self.incident_type=='loss' and not self.has_loss:
            raise ValidationError('حدد قيمة الخسارة الموثقة، أو استخدم نوع حادث لحين تقديرها.')
        if self.risk_id and self.risk_id.company_id!=self.company_id:
            raise AccessError('الخطر المرتبط من شركة أخرى.')
        if self.severity in ('high','critical') and not self.treatment_id:
            raise ValidationError('يلزم إجراء تصحيح موثق للحادث المرتفع أو الحرج.')
        if self.treatment_id and self.treatment_id.company_id!=self.company_id:
            raise AccessError('الإجراء المرتبط من شركة أخرى.')

class ERMContinuity(models.Model):
    _name='dmc.erm.continuity.plan'
    _description='تحليل الأثر وخطة استمرارية الأعمال'
    _inherit=['dmc.erm.record.mixin']
    process_id=fields.Many2one('dmc.audit.process',required=True,string='العملية الحرجة')
    version=fields.Char(required=True,string='الإصدار')
    criticality=fields.Selection([('low','منخفضة'),('medium','متوسطة'),('high','مرتفعة'),('critical','حرجة')],required=True,string='أهمية العملية')
    business_impact=fields.Text(required=True,string='تحليل أثر توقف العملية')
    dependencies=fields.Text(required=True,string='الناس والأنظمة والمواقع والموردون')
    maximum_outage_minutes=fields.Integer(required=True,string='أقصى انقطاع مقبول بالدقائق')
    rto_minutes=fields.Integer(required=True,string='زمن الاستعادة المستهدف بالدقائق')
    rpo_minutes=fields.Integer(required=True,string='فقد البيانات المقبول بالدقائق')
    recovery_strategy=fields.Text(required=True,string='خطة الاستعادة والمسؤوليات والبدائل')
    communications=fields.Text(required=True,string='خطة الاتصال والتصعيد')
    next_test_due=fields.Date(required=True,string='موعد التمرين التالي')
    test_ids=fields.One2many('dmc.erm.continuity.test','plan_id',string='اختبارات الاستعادة')
    _unique_version=models.Constraint('UNIQUE(company_id,process_id,version)','إصدار الاستمرارية لهذه العملية موجود بالفعل.')
    def _erm_validate(self):
        super()._erm_validate()
        if not 0<self.rto_minutes<=self.maximum_outage_minutes or not 0<=self.rpo_minutes<=self.maximum_outage_minutes:
            raise ValidationError('حد الانقطاع وزمن الاستعادة وفقد البيانات غير متسقة.')
        if self.process_id.dmc_sector not in self.company_id.dmc_active_sectors():
            raise ValidationError('العملية ليست من قطاعات الشركة المفعلة.')

class ERMContinuityTest(models.Model):
    _name='dmc.erm.continuity.test'
    _description='نتائج اختبار استمرارية الأعمال والاستعادة'
    _inherit=['dmc.erm.record.mixin']
    plan_id=fields.Many2one('dmc.erm.continuity.plan',required=True,ondelete='restrict',string='الخطة والإصدار')
    test_date=fields.Date(required=True,index=True,string='تاريخ التمرين')
    scenario=fields.Text(required=True,string='السيناريو ونطاق الاختبار')
    observed_rto=fields.Integer(required=True,string='زمن الاستعادة الفعلي بالدقائق')
    observed_rpo=fields.Integer(required=True,string='فقد البيانات الفعلي بالدقائق')
    findings=fields.Text(required=True,string='نتائج التمرين')
    result=fields.Selection([('pass','مطابق'),('fail','غير مطابق')],compute='_compute_result',store=True,string='نتيجة الحدود الزمنية')
    treatment_id=fields.Many2one('dmc.erm.treatment',ondelete='restrict',string='إجراء معالجة')
    @api.depends('plan_id.rto_minutes','plan_id.rpo_minutes','observed_rto','observed_rpo')
    def _compute_result(self):
        for r in self:
            r.result='pass' if r.observed_rto<=r.plan_id.rto_minutes and r.observed_rpo<=r.plan_id.rpo_minutes else 'fail'
    def _erm_validate(self):
        super()._erm_validate()
        if self.plan_id.company_id!=self.company_id or self.plan_id.state!='approved' or self.test_date>fields.Date.context_today(self) or self.observed_rto<0 or self.observed_rpo<0:
            raise ValidationError('الخطة وتاريخ ونتيجة التمرين غير صالحة.')
        if self.result=='fail' and not self.treatment_id:
            raise ValidationError('فشل التمرين يتطلب إجراء معالجة مرتبطًا بخطر.')
        if self.treatment_id and self.treatment_id.company_id!=self.company_id:
            raise ValidationError('إجراء المعالجة ليس من نفس الشركة.')

# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from .audit import lock, MANAGER, AUDITOR, guard_initial_defaults
from .sector import SECTORS

ASSERTIONS=[('occurrence','الحدوث والوجود'),('completeness','الاكتمال'),('accuracy','الدقة والقياس'),('cutoff','الفصل الزمني'),('valuation','التقييم والتخصيص'),('rights','الحقوق والالتزامات'),('presentation','العرض والإفصاح'),('authorization','التفويض والامتثال')]
COSO=[('environment','بيئة الرقابة'),('risk','تقييم المخاطر'),('activities','أنشطة الرقابة'),('information','المعلومات والاتصال'),('monitoring','المتابعة')]

class AuditProcess(models.Model):
    _inherit='dmc.audit.process'
    dmc_sector=fields.Selection(SECTORS,required=True,default='common',index=True,string='قطاع النشاط')

class AuditControl(models.Model):
    _inherit='dmc.audit.control'
    dmc_assertion=fields.Selection(ASSERTIONS,string='تأكيد الرقابة المالية')
    dmc_coso=fields.Selection(COSO,default='activities',required=True,string='مكوّن COSO')
    dmc_risk_statement=fields.Text(string='الخطر الذي يعالجه الاختبار')
    dmc_control_design=fields.Text(string='تصميم الرقابة المتوقعة')
    dmc_frequency=fields.Selection([('transaction','كل معاملة'),('daily','يومي'),('monthly','شهري'),('quarterly','ربع سنوي'),('annual','سنوي')],default='transaction',string='تواتر الرقابة')
    dmc_control_type=fields.Selection([('preventive','وقائية'),('detective','كاشفة'),('corrective','تصحيحية')],default='detective',string='نوع الرقابة')

class Charter(models.Model):
    _name='dmc.audit.charter'
    _inherit=['mail.thread','mail.activity.mixin']
    _description='ميثاق التدقيق الداخلي'
    _order='id desc'
    name=fields.Char(required=True,string='اسم الميثاق')
    company_id=fields.Many2one('res.company',required=True,default=lambda self:self.env.company,index=True,string='الشركة')
    version=fields.Char(required=True,string='الإصدار')
    mandate=fields.Text(required=True,string='التفويض والهدف والنطاق')
    reporting=fields.Text(required=True,string='الاستقلال التنظيمي وخطوط الرفع إلى المجلس')
    authority=fields.Text(required=True,string='سلطة الوصول والسرية والقيود')
    resources=fields.Text(required=True,string='الموارد والكفاءة وضمان الجودة')
    board_ref=fields.Char(required=True,string='مرجع قرار اعتماد المجلس / لجنة التدقيق')
    board_evidence=fields.Binary(required=True,attachment=False,string='محضر أو وثيقة الاعتماد')
    board_evidence_name=fields.Char(string='اسم الملف')
    prepared_by=fields.Many2one('res.users',default=lambda s:s.env.user,required=True,readonly=True,string='المعدّ')
    approver_id=fields.Many2one('res.users',readonly=True,string='موثق قرار الاعتماد')
    approved_at=fields.Datetime(readonly=True,string='وقت توثيق الاعتماد')
    state=fields.Selection([('draft','مسودة'),('approved','موثق ومعتمد'),('retired','مستبدل')],required=True,default='draft',tracking=True,string='الحالة')
    _uniq=models.Constraint('UNIQUE(company_id,version)','إصدار الميثاق موجود للشركة.')
    @api.model_create_multi
    def create(self,vals):
        guard_initial_defaults(self,vals,{"state":"draft","prepared_by":self.env.uid,"approver_id":False,"approved_at":False})
        if any(v.get('state','draft')!='draft' or v.get('approver_id') or v.get('approved_at') or v.get('prepared_by',self.env.uid)!=self.env.uid for v in vals):
            raise AccessError('لا تسجل ميثاقًا معتمدًا مباشرة.')
        return super().create(vals)
    def write(self,vals):
        self.check_access('write'); lock(self)
        if {'state','approver_id','prepared_by','approved_at'}.intersection(vals) or any(x.state!='draft' for x in self):
            raise AccessError('استخدم سير اعتماد الميثاق؛ النسخة المعتمدة محمية.')
        return super().write(vals)
    def action_approve(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft' or self.prepared_by==self.env.user or not self.env.user.has_group(MANAGER):
            raise AccessError('توثيق الاعتماد لمراجع مستقل مخول.')
        if not self.board_ref or not self.board_evidence:
            raise ValidationError('قرار المجلس أو لجنة التدقيق ودليل الاعتماد مطلوبان.')
        return super().write({'state':'approved','approver_id':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_retire(self):
        self.ensure_one(); self.check_access('write'); lock(self)
        if self.state!='approved' or not self.env.user.has_group(MANAGER):
            raise AccessError('لا يمكن استبدال الميثاق غير المعتمد.')
        return super().write({'state':'retired'})
    def unlink(self):
        if any(r.state!='draft' for r in self):raise AccessError('لا يحذف ميثاق معتمد.')
        return super().unlink()

class CorporateRisk(models.Model):
    _name='dmc.audit.risk'
    _inherit=['mail.thread','mail.activity.mixin']
    _description='سجل المخاطر والرقابة المؤسسية'
    _order='residual_score desc,id desc'
    name=fields.Char(required=True,string='عنوان الخطر')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    process_id=fields.Many2one('dmc.audit.process',required=True,ondelete='restrict',index=True,string='العملية')
    sector=fields.Selection(related='process_id.dmc_sector',store=True,string='قطاع النشاط')
    risk_event=fields.Text(required=True,string='حدث الخطر وأسبابه وآثاره')
    owner_id=fields.Many2one('res.users',required=True,string='مالك الخطر')
    appetite=fields.Text(required=True,string='حدود القبول والأثر المقبول')
    inherent_likelihood=fields.Integer(required=True,string='احتمال الخطر المتأصل')
    inherent_impact=fields.Integer(required=True,string='أثر الخطر المتأصل')
    residual_likelihood=fields.Integer(required=True,string='احتمال الخطر المتبقي')
    residual_impact=fields.Integer(required=True,string='أثر الخطر المتبقي')
    inherent_score=fields.Integer(compute='_compute_score',store=True,aggregator='avg',string='درجة الخطر المتأصل')
    residual_score=fields.Integer(compute='_compute_score',store=True,aggregator='avg',string='درجة الخطر المتبقي')
    response=fields.Selection([('avoid','تجنب'),('reduce','تخفيض'),('transfer','نقل / مشاركة'),('accept','قبول موثق')],required=True,string='الاستجابة')
    response_plan=fields.Text(required=True,string='خطة المعالجة')
    review_due=fields.Date(required=True,string='تاريخ المراجعة التالية')
    control_ids=fields.One2many('dmc.audit.risk.control','risk_id',string='مصفوفة الرقابة')
    supersedes_id=fields.Many2one('dmc.audit.risk',readonly=True,ondelete='restrict',copy=False,string='التقييم السابق')
    approved_by=fields.Many2one('res.users',readonly=True,string='مراجع تقييم المخاطر')
    approved_at=fields.Datetime(readonly=True,string='وقت الاعتماد')
    state=fields.Selection([('draft','قيد التقييم'),('approved','تقييم معتمد'),('closed','مغلق')],default='draft',required=True,tracking=True,string='الحالة')
    @api.depends('inherent_likelihood','inherent_impact','residual_likelihood','residual_impact')
    def _compute_score(self):
        for r in self:
            r.inherent_score=r.inherent_likelihood*r.inherent_impact
            r.residual_score=r.residual_likelihood*r.residual_impact
    @api.constrains('inherent_likelihood','inherent_impact','residual_likelihood','residual_impact','company_id','process_id')
    def _check(self):
        for r in self:
            if not all(1<=x<=5 for x in [r.inherent_likelihood,r.inherent_impact,r.residual_likelihood,r.residual_impact]):
                raise ValidationError('أدخل تقييمًا موثقًا بين 1 و5؛ لا تفترض درجات مخاطر.')
            if r.company_id not in self.env.companies or r.sector not in r.company_id.dmc_active_sectors():
                raise ValidationError('الشركة أو قطاع العملية غير مفعّل.')
    @api.model_create_multi
    def create(self,vals):
        guard_initial_defaults(self,vals,{"state":"draft","approved_by":False,"approved_at":False,"supersedes_id":False,"create_uid":False,"create_date":False})
        if any(v.get('state','draft')!='draft' or v.get('approved_by') or v.get('approved_at') or v.get('supersedes_id') or 'create_uid' in v or 'create_date' in v for v in vals):
            raise AccessError('لا تُنشأ مخاطر معتمدة مباشرة.')
        return super().create(vals)
    def write(self,vals):
        self.check_access('write');lock(self)
        if {'state','approved_by','approved_at','supersedes_id','create_uid','create_date'}.intersection(vals) or any(r.state!='draft' for r in self):
            raise AccessError('التقييم المعتمد محمي؛ استخدم إجراءات المراجعة.')
        return super().write(vals)
    def action_approve(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft' or self.owner_id==self.env.user or self.create_uid==self.env.user or not (self.env.user.has_group(MANAGER) or self.env.user.has_group('dmc_trade_quality.group_dmc_risk_reviewer')):
            raise AccessError('يتطلب تقييم الخطر اعتمادًا مستقلًا عن المعدّ المسجل ومالك الخطر.')
        if self.response=='reduce' and not self.control_ids:
            raise ValidationError('تخفيض الخطر يتطلب رقابة محددة ومالكًا وأدلة.')
        if self.residual_score<self.inherent_score and not self.control_ids:
            raise ValidationError('لا تخفّض خطرًا متبقيًا دون توثيق رقابة.')
        if any(c.effectiveness=='not_tested' for c in self.control_ids) and self.residual_score<self.inherent_score:
            raise ValidationError('لا تُخفّض الخطر المتبقي اعتمادًا على رقابة لم تُختبر.')
        older=self.supersedes_id
        if older:
            lock(older)
            if older.state!='approved' or older.company_id!=self.company_id or older.process_id!=self.process_id:
                raise ValidationError('التقييم السابق لم يعد صالحًا للاستبدال.')
            super(CorporateRisk,older).write({'state':'closed'})
        return super().write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_revision(self):
        self.ensure_one();self.check_access('read')
        if not (self.env.user.has_group(MANAGER) or self.env.user.has_group('dmc_trade_quality.group_dmc_risk_reviewer')) or self.state!='approved':
            raise AccessError('إعادة التقييم تحتاج صلاحية اعتماد.')
        copy=self.copy({'state':'draft','approved_by':False,'approved_at':False,'name':self.name+' / إعادة تقييم'})
        super(CorporateRisk,copy).write({'supersedes_id':self.id})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':copy.id,'view_mode':'form','target':'current'}
    def unlink(self):
        if any(r.state!='draft' for r in self):raise AccessError('لا يحذف تقييم خطر معتمد.')
        return super().unlink()

class RiskControl(models.Model):
    _name='dmc.audit.risk.control'
    _description='ضابط الرقابة الداخلية'
    risk_id=fields.Many2one('dmc.audit.risk',required=True,ondelete='cascade',index=True,string='الخطر')
    company_id=fields.Many2one(related='risk_id.company_id',store=True,index=True)
    control_id=fields.Many2one('dmc.audit.control',required=True,ondelete='restrict',string='معيار الرقابة')
    owner_id=fields.Many2one('res.users',required=True,string='مسؤول تطبيق الرقابة')
    control_description=fields.Text(required=True,string='إجراء الرقابة المطبق')
    design=fields.Selection([('not_reviewed','لم يقيّم'),('adequate','تصميم ملائم'),('deficient','تصميم قاصر')],default='not_reviewed',required=True,string='تقييم التصميم')
    effectiveness=fields.Selection([('not_tested','لم يختبر'),('effective','فعال'),('partial','فعال جزئيًا'),('ineffective','غير فعال')],default='not_tested',required=True,string='فعالية التشغيل')
    workpaper_id=fields.Many2one('mgmtsystem.verification.line',string='ورقة عمل التدقيق الصادرة',ondelete='restrict')
    evidence_ref=fields.Char(string='مرجع دليل الاختبار')
    @api.constrains('risk_id','control_id','workpaper_id','effectiveness','design','evidence_ref','owner_id')
    def _check(self):
        for r in self:
            if r.risk_id.process_id!=r.control_id.process_id:
                raise ValidationError('الضابط يجب أن ينتمي إلى العملية محل الخطر.')
            if r.effectiveness!='not_tested' or r.design!='not_reviewed':
                wp=r.workpaper_id
                if not wp or wp.audit_id.state!='done' or wp.audit_id.dmc_stage!='issued' or wp.dmc_control_id!=r.control_id or wp.company_id!=r.company_id or not r.evidence_ref or r.owner_id in wp.audit_id.auditor_user_ids:
                    raise ValidationError('التقييم يحتاج ورقة عمل صادرة لنفس الضابط والشركة، ومستقلة عن مالك الرقابة.')
                if r.effectiveness=='effective' and wp.dmc_result!='pass':
                    raise ValidationError('لا تصنّف الرقابة فعالة مع اختبار غير مطابق.')
    @api.model_create_multi
    def create(self,vals):
        defaults=self.default_get(['risk_id'])
        vals=[dict(defaults,**v) for v in vals]
        risks=self.env['dmc.audit.risk'].browse(sorted({x['risk_id'] for x in vals if x.get('risk_id')})); risks.check_access('write');lock(risks);risks.check_access('write')
        if any(r.state!='draft' for r in risks):raise AccessError('مصفوفة الخطر المعتمد محمية.')
        return super().create(vals)
    def write(self,vals):
        risks=self.risk_id; risks.check_access('write');lock(risks)
        if any(r.state!='draft' for r in risks) or 'risk_id' in vals:raise AccessError('لا تعدل مصفوفة خطر معتمد.')
        return super().write(vals)
    def unlink(self):
        risks=self.risk_id;risks.check_access('write');lock(risks)
        if any(r.state!='draft' for r in risks):raise AccessError('لا تحذف رقابة من خطر معتمد.')
        return super().unlink()

class AuditProgram(models.Model):
    _inherit='dmc.audit.program'
    dmc_charter_id=fields.Many2one('dmc.audit.charter',ondelete='restrict',string='ميثاق التدقيق المعتمد')
    dmc_risk_ids=fields.Many2many('dmc.audit.risk',string='المخاطر المعتمدة محل التغطية')
    dmc_board_plan_ref=fields.Char(string='مرجع اعتماد الخطة من المجلس')
    dmc_board_plan_evidence=fields.Binary(attachment=False,string='دليل اعتماد الخطة')
    dmc_board_plan_filename=fields.Char(string='اسم الملف')
    dmc_resource_plan=fields.Text(string='خطة الموارد والساعات والكفاءات')
    dmc_independence=fields.Text(string='تقييم الاستقلال وتعارض المصالح')
    def action_approve(self):
        self.ensure_one()
        charter=self.dmc_charter_id
        if not charter or charter.state!='approved' or charter.company_id!=self.company_id:
            raise ValidationError('يتطلب البرنامج ميثاق تدقيق معتمد لنفس الشركة.')
        if not all([self.dmc_board_plan_ref,self.dmc_board_plan_evidence,self.dmc_resource_plan,self.dmc_independence]) or not self.dmc_risk_ids:
            raise ValidationError('وثق موافقة المجلس والموارد والاستقلال وتقييم المخاطر المرتبط قبل اعتماد الخطة.')
        if any(r.state!='approved' or r.company_id!=self.company_id for r in self.dmc_risk_ids):
            raise ValidationError('اربط تقييمات مخاطر معتمدة للشركة نفسها.')
        if any(a.dmc_process_id not in self.dmc_risk_ids.process_id for a in self.engagement_ids):
            raise ValidationError('كل مهمة تحتاج تقييم مخاطر معتمد للعمليّة نفسها.')
        return super().action_approve()

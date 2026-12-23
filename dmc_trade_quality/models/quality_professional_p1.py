from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .quality import APPROVER
import math
from .audit import lock

class ControlledQualityRecord(models.AbstractModel):
    _name='dmc.quality.controlled.record'
    _description='سجل جودة خاضع لاعتماد مستقل'
    name=fields.Char(required=True,string='الاسم')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    state=fields.Selection([('draft','مسودة'),('approved','معتمد')],default='draft',required=True,readonly=True,tracking=True)
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المعتمد')
    approved_at=fields.Datetime(readonly=True,copy=False,string='وقت الاعتماد')
    def _dmc_protected_fields(self):return {'state','approved_by','approved_at'}
    @api.model_create_multi
    def create(self,vals_list):
        protected=self._dmc_protected_fields();defaults=self.default_get(list(protected))
        for v in vals_list:
            v=dict(defaults,**v)
            if v.get('state','draft')!='draft' or any(v.get(k) for k in protected-{'state'}):raise AccessError('لا ينشأ سجل خاضع للاعتماد بوضع معتمد.')
        return super().create(vals_list)
    def write(self,vals):
        self.check_access('write');lock(self)
        if self._dmc_protected_fields().intersection(vals) or any(r.state!='draft' for r in self):raise AccessError('لا يجوز تعديل سجل معتمد أو بيانات الاعتماد.')
        return super().write(vals)
    def unlink(self):
        self.check_access('unlink');lock(self)
        if any(r.state!='draft' for r in self):raise AccessError('لا يجوز حذف سجل معتمد.')
        return super().unlink()
    def _dmc_validate_approval(self):return {}
    def action_approve(self):
        self.ensure_one();self.check_access('write');lock(self)
        if not self.env.user.has_group(APPROVER) or self.create_uid==self.env.user:raise AccessError('يلزم اعتماد مستقل عن المنشئ.')
        if self.state!='draft':raise ValidationError('السجل ليس مسودة.')
        extra=self._dmc_validate_approval()
        return super(ControlledQualityRecord,self).write(dict(extra,state='approved',approved_by=self.env.uid,approved_at=fields.Datetime.now()))

class QualityCalibration(models.Model):
    _name='dmc.quality.calibration'
    _description='شهادة معايرة أداة قياس'
    _inherit=['dmc.quality.controlled.record','mail.thread']
    _check_company_auto=True
    instrument_serial=fields.Char(required=True,string='الرقم التسلسلي للأداة')
    certificate_ref=fields.Char(required=True,string='مرجع الشهادة')
    calibrated_date=fields.Date(required=True,string='تاريخ المعايرة')
    valid_until=fields.Date(required=True,string='صالحة حتى')
    lab=fields.Char(required=True,string='المختبر / جهة المعايرة')
    evidence=fields.Binary(required=True,attachment=False,string='شهادة المعايرة')
    def _dmc_validate_approval(self):
        if not self.evidence or self.calibrated_date>self.valid_until or self.calibrated_date>fields.Date.context_today(self):raise ValidationError('تحقق من الشهادة وتواريخ المعايرة.')
        return {}

class QualityTemplateControlled(models.Model):
    _inherit='dmc.trade.quality.template'
    dmc_revision=fields.Char(default='1',required=True,string='الإصدار',copy=False)
    dmc_specification_ref=fields.Char(string='مرجع المواصفة الفنية')
    dmc_effective_date=fields.Date(string='تاريخ السريان')
    def _dmc_require_unused(self):
        lock(self)
        if self and self.env['dmc.trade.quality.inspection'].sudo().search_count([('template_id','in',self.ids),('state','!=','draft')]):raise AccessError('أنشئ إصدارًا جديدًا؛ القالب مستخدم بالفعل.')
    def write(self,vals):
        if set(vals)&{'name','material','phase','company_id','line_ids','dmc_revision','dmc_specification_ref','dmc_effective_date'}:self._dmc_require_unused()
        return super().write(vals)
    def unlink(self):self._dmc_require_unused();return super().unlink()

class QualityTemplateNumeric(models.Model):
    _inherit='dmc.trade.quality.template.line'
    dmc_numeric=fields.Boolean(string='قياس رقمي')
    dmc_unit=fields.Char(string='وحدة القياس')
    dmc_lower=fields.Float(string='الحد الأدنى',digits=(16,6))
    dmc_upper=fields.Float(string='الحد الأعلى',digits=(16,6))
    dmc_calibration_required=fields.Boolean(string='معايرة إلزامية')
    @api.constrains('dmc_numeric','dmc_unit','dmc_lower','dmc_upper','dmc_calibration_required')
    def _dmc_numeric_limits(self):
        for r in self:
            if r.dmc_numeric and (not r.dmc_unit or not math.isfinite(r.dmc_lower) or not math.isfinite(r.dmc_upper) or r.dmc_lower>r.dmc_upper):raise ValidationError('القياس الرقمي يتطلب وحدة وحدودًا صحيحة.')
            if r.dmc_calibration_required and not r.dmc_numeric:raise ValidationError('اشترط القياس الرقمي قبل المعايرة.')
    @api.model_create_multi
    def create(self,vals_list):
        default=self.default_get(['template_id']).get('template_id')
        self.env['dmc.trade.quality.template'].browse([v.get('template_id',default) for v in vals_list if v.get('template_id',default)])._dmc_require_unused()
        return super().create(vals_list)
    def write(self,vals):
        parents=self.template_id
        if vals.get('template_id'):parents|=self.env['dmc.trade.quality.template'].browse(vals['template_id'])
        parents._dmc_require_unused();return super().write(vals)
    def unlink(self):self.template_id._dmc_require_unused();return super().unlink()

class QualityMeasuredLine(models.Model):
    _inherit='dmc.trade.quality.line'
    dmc_template_line_id=fields.Many2one('dmc.trade.quality.template.line',ondelete='restrict',readonly=True,string='بند المواصفة')
    dmc_numeric=fields.Boolean(related='dmc_template_line_id.dmc_numeric',string='قياس رقمي')
    dmc_unit=fields.Char(related='dmc_template_line_id.dmc_unit',string='الوحدة')
    dmc_lower=fields.Float(related='dmc_template_line_id.dmc_lower',string='الحد الأدنى')
    dmc_upper=fields.Float(related='dmc_template_line_id.dmc_upper',string='الحد الأعلى')
    dmc_numeric_recorded=fields.Boolean(string='تم تسجيل القياس')
    dmc_numeric_value=fields.Float(digits=(16,6),string='القراءة الفعلية')
    dmc_calibration_id=fields.Many2one('dmc.quality.calibration',ondelete='restrict',string='شهادة المعايرة')

class QualityInspectionNumeric(models.Model):
    _inherit='dmc.trade.quality.inspection'
    def _dmc_validate_numeric(self):
        self.ensure_one();lock(self.template_id)
        if self.template_id.dmc_effective_date and fields.Datetime.context_timestamp(self,self.inspection_date).date()<self.template_id.dmc_effective_date:raise ValidationError('لم يدخل هذا الإصدار حيز السريان عند الفحص.')
        numeric=self.template_id.line_ids.filtered('dmc_numeric')
        if numeric and not self.template_id.dmc_specification_ref:raise ValidationError('القياس الرقمي يتطلب مرجع مواصفة.')
        for rule in numeric:
            lines=self.line_ids.filtered(lambda l:l.dmc_template_line_id==rule)
            if len(lines)!=1:raise ValidationError('يجب استكمال بند القياس الرقمي دون تكرار.')
            l=lines[0]
            if not l.dmc_numeric_recorded or not math.isfinite(l.dmc_numeric_value):raise ValidationError('سجل قيمة القياس الفعلية، ولو كانت صفرًا.')
            expected='pass' if rule.dmc_lower<=l.dmc_numeric_value<=rule.dmc_upper else 'fail'
            if l.result!=expected:raise ValidationError('النتيجة لا تطابق الحدود الرقمية المعتمدة.')
            cal=l.dmc_calibration_id
            if rule.dmc_calibration_required or cal:
                day=fields.Datetime.context_timestamp(self,self.inspection_date).date()
                if not cal or cal.company_id!=self.company_id or cal.state!='approved' or not cal.calibrated_date<=day<=cal.valid_until:raise ValidationError('المعايرة غير معتمدة أو غير صالحة بتاريخ الفحص.')
    def action_submit(self):
        self.ensure_one();self.check_access('write');self._lock_records();self._dmc_validate_numeric();return super().action_submit()
    def action_accept(self):
        self.ensure_one();self.check_access('write');self._lock_records();self._dmc_validate_numeric();return super().action_accept()

class QualitySupplierQualification(models.Model):
    _name='dmc.quality.supplier.qualification'
    _description='تأهيل مورد معتمد'
    _inherit=['dmc.quality.controlled.record','mail.thread']
    _check_company_auto=True
    partner_id=fields.Many2one('res.partner',required=True,check_company=True,string='المورد')
    product_id=fields.Many2one('product.product',check_company=True,string='الصنف، فارغ لتأهيل المورد العام')
    valid_from=fields.Date(required=True,string='بداية الصلاحية')
    valid_until=fields.Date(required=True,string='نهاية الصلاحية')
    assessment=fields.Text(required=True,string='معايير التقييم ونتيجته')
    evidence=fields.Binary(attachment=False,required=True,string='أدلة التأهيل')
    def _dmc_validate_approval(self):
        if not self.evidence or not self.assessment or self.valid_from>self.valid_until or self.valid_until<fields.Date.context_today(self):raise ValidationError('أكمل تقييم وتأهيل المورد الصالح.')
        return {}

class QualitySupplierCompany(models.Model):
    _inherit='res.company'
    dmc_quality_require_qualification=fields.Boolean(string='اشتراط تأهيل المورد قبل اعتماد المشتريات')
    @api.model_create_multi
    def create(self,vals_list):
        default=self.default_get(['dmc_quality_require_qualification']).get('dmc_quality_require_qualification',False)
        if any(v.get('dmc_quality_require_qualification',default) for v in vals_list) and not self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager'):
            raise AccessError('تهيئة شرط تأهيل المورد تتطلب مدير نظام الإدارة.')
        return super().create(vals_list)
    def write(self,vals):
        if 'dmc_quality_require_qualification' in vals:
            if not self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager'):raise AccessError('تهيئة شرط تأهيل المورد تتطلب مدير نظام الإدارة.')
            if not vals['dmc_quality_require_qualification'] and any(self.mapped('dmc_quality_require_qualification')):raise AccessError('لا يجوز إلغاء شرط تأهيل مورد مفعّل دون قرار تغيير رقابي مستقل.')
        return super().write(vals)

class QualifiedPurchaseOrder(models.Model):
    _inherit='purchase.order'
    def _dmc_check_qualification(self):
        for order in self.filtered(lambda x:x.company_id.dmc_quality_require_qualification and x.state not in ('purchase','done','cancel')):
            company=order.company_id;day=fields.Date.context_today(order)
            qualifications=self.env['dmc.quality.supplier.qualification'].sudo().search([('company_id','=',company.id),('partner_id.commercial_partner_id','=',order.partner_id.commercial_partner_id.id),('state','=','approved'),('valid_from','<=',day),('valid_until','>=',day)])
            for line in order.order_line.filtered(lambda l:not l.display_type and l.product_id):
                if not any(not q.product_id or q.product_id==line.product_id for q in qualifications):raise ValidationError('تأهيل المورد لهذا الصنف غير معتمد أو منتهي؛ لا يمكن اعتماد أمر الشراء.')
    def button_confirm(self):self._dmc_check_qualification();return super().button_confirm()
    def button_approve(self,force=False):self._dmc_check_qualification();return super().button_approve(force=force)

class QualityComplaint(models.Model):
    _name='dmc.quality.complaint'
    _description='شكوى جودة عميل'
    _inherit=['dmc.quality.controlled.record','mail.thread']
    _check_company_auto=True
    partner_id=fields.Many2one('res.partner',required=True,check_company=True,string='العميل')
    manager_id=fields.Many2one('res.users',string='مدير معالجة عدم المطابقة',tracking=True)
    sale_id=fields.Many2one('sale.order',check_company=True,string='أمر البيع')
    return_picking_id=fields.Many2one('stock.picking',check_company=True,string='مرتجع أو حركة التسليم المرتبطة')
    received_date=fields.Date(required=True,default=fields.Date.context_today,string='تاريخ البلاغ')
    due_date=fields.Date(required=True,string='مهلة المعالجة')
    description=fields.Text(required=True,string='وصف الشكوى')
    nonconformity_id=fields.Many2one('mgmtsystem.nonconformity',readonly=True,copy=False,check_company=True,ondelete='restrict',string='حالة عدم المطابقة')
    resolution=fields.Text(string='التسوية والرد على العميل')
    evidence=fields.Binary(attachment=False,string='دليل المعالجة والتواصل')
    def _dmc_protected_fields(self):return super()._dmc_protected_fields()|{'nonconformity_id'}
    @api.constrains('partner_id','sale_id','return_picking_id','received_date','due_date')
    def _dmc_links(self):
        for r in self:
            if r.received_date>r.due_date or r.sale_id and r.sale_id.partner_id.commercial_partner_id!=r.partner_id.commercial_partner_id or r.return_picking_id and r.return_picking_id.partner_id.commercial_partner_id!=r.partner_id.commercial_partner_id:raise ValidationError('العميل أو مهمة المعالجة غير متطابقة مع المعاملة.')
    def write(self,vals):
        if 'manager_id' in vals and any(r.nonconformity_id and r.manager_id.id!=vals['manager_id'] for r in self):
            raise AccessError('لا يجوز تغيير مدير الشكوى بعد فتح حالة عدم المطابقة.')
        return super().write(vals)
    def action_create_nc(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft' or self.nonconformity_id:raise ValidationError('إما أن الحالة موجودة أو الشكوى معتمدة.')
        manager=self.manager_id
        if not manager or not manager.active or manager==self.env.user or manager==self.create_uid or self.company_id not in manager.company_ids or not manager.with_user(manager).has_group(APPROVER):
            raise ValidationError('حدد مدير جودة مستقلًا ومخولًا في شركة الشكوى قبل فتح حالة عدم المطابقة.')
        nc=self.env['mgmtsystem.nonconformity'].with_context({k:v for k,v in self.env.context.items() if not k.startswith('default_') and k!='is_writing'}).create({'name':'شكوى جودة - '+self.name,'company_id':self.company_id.id,'partner_id':self.partner_id.id,'description':self.description,'reference':self.name,'res_model':self._name,'res_id':self.id,'responsible_user_id':self.env.uid,'manager_user_id':manager.id})
        return super(ControlledQualityRecord,self).write({'nonconformity_id':nc.id})
    def _dmc_validate_approval(self):
        nc=self.nonconformity_id
        if not nc or nc.company_id!=self.company_id or nc.partner_id.commercial_partner_id!=self.partner_id.commercial_partner_id or nc.state!='done' or not nc.cause_ids or not nc.analysis or not nc.action_ids.filtered(lambda a:a.type_action=='correction') or not nc.evaluation_comments or not self.resolution or not self.evidence or any(not a.stage_id.is_ending for a in (nc.action_ids|nc.immediate_action_id)):raise ValidationError('يلزم إغلاق التحقيق والإجراءات التصحيحية وإثبات المعالجة والرد.')
        if self.env.user in (nc.responsible_user_id|nc.action_ids.user_id|nc.immediate_action_id.user_id):raise AccessError('يلزم مراجع مستقل عن منفذي المعالجة.')
        return {}

class QualityDocumentRevision(models.Model):
    _name='dmc.quality.document.revision'
    _description='إصدار وثيقة جودة معتمد'
    _inherit=['dmc.quality.controlled.record','mail.thread']
    _check_company_auto=True
    page_id=fields.Many2one('document.page',required=True,ondelete='restrict',check_company=True,string='الوثيقة')
    history_id=fields.Many2one('document.page.history',required=True,ondelete='restrict',string='مراجعة سجل الوثيقة')
    revision=fields.Char(required=True,string='رقم الإصدار')
    effective_date=fields.Date(required=True,string='سريان الإصدار')
    supersedes_id=fields.Many2one('dmc.quality.document.revision',check_company=True,ondelete='restrict',string='يحل محل الإصدار')
    change_reason=fields.Text(required=True,string='سبب الإصدار')
    approved_content=fields.Html(readonly=True,copy=False,string='محتوى النسخة المعتمدة')
    current=fields.Boolean(compute='_compute_current_revision',string='آخر إصدار معتمد')
    def _dmc_protected_fields(self):return super()._dmc_protected_fields()|{'approved_content'}
    def _compute_current_revision(self):
        for r in self:
            latest=self.search([('company_id','=',r.company_id.id),('page_id','=',r.page_id.id),('state','=','approved')],order='approved_at desc,id desc',limit=1) if r.page_id else self.browse()
            r.current=r.state=='approved' and latest==r
    @api.constrains('page_id','history_id','company_id')
    def _dmc_links(self):
        for r in self:
            if r.history_id.page_id!=r.page_id or r.page_id.company_id and r.page_id.company_id!=r.company_id:raise ValidationError('مرجع مراجعة الوثيقة أو الشركة غير مطابق.')
    def _dmc_validate_approval(self):
        self.page_id.check_access('read');self.history_id.check_access('read')
        lock(self.page_id)
        if self.page_id.type!='content' or self.history_id!=self.page_id.history_head or self.history_id.create_uid==self.env.user or self.effective_date>fields.Date.context_today(self) or not self.history_id.content:raise ValidationError('يجب اعتماد آخر مراجعة محتوى سارية بواسطة مستقل عن محررها.')
        prior=self.search([('company_id','=',self.company_id.id),('page_id','=',self.page_id.id),('state','=','approved')],order='approved_at desc,id desc',limit=1)
        if self.supersedes_id!=prior or prior and self.effective_date<prior.effective_date or self.search_count([('company_id','=',self.company_id.id),('page_id','=',self.page_id.id),('state','=','approved'),('revision','=',self.revision)]):raise ValidationError('تسلسل إصدار الوثيقة غير صحيح أو الإصدار مكرر.')
        return {'approved_content':self.history_id.content}

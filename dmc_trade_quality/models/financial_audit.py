# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from collections import defaultdict
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.float_utils import float_compare
from .audit import lock

RULES=[
    ('journal_reference','قيود اليومية العامة دون مرجع'),
    ('journal_balance','مطابقة توازن القيود المرحلة'),
    ('bill_reference','فواتير الموردين دون مرجع خارجي'),
    ('duplicate_bill','اشتباه تكرار مرجع فاتورة المورد'),
    ('vendor_payment_link','دفعات الموردين غير المرتبطة بفواتير'),
    ('unreconciled_bank','حركات بنكية غير مسوّاة'),
    ('receivable_overdue','الذمم المدينة المتأخرة الحالية'),
    ('sales_invoice_link','فواتير المبيعات دون مرجع أمر بيع'),
    ('purchase_overreceipt','استلامات شراء تتجاوز الكمية المطلوبة'),
    ('sale_overdelivery','تسليمات تتجاوز الكمية المباعة'),
    ('negative_stock','مخزون سالب في المواقع الداخلية'),
    ('credit_note_origin','إشعارات دائنة دون ربط بالمستند الأصلي'),
    ('manufacturing_output','أوامر إنتاج مكتملة دون كمية منتج'),
    ('asset_serial_duplicate','تكرار الرقم التسلسلي للمعدات'),
    ('bill_vs_receipt','الفواتير المرحلة تتجاوز الاستلام الفعلي'),
    ('trip_financial_integrity','إقفال الرحلات مقابل المستندات المالية المرحلة'),
    ('trip_delivery_integrity','مطابقة إثباتات التسليم مع تخصيص الشحنات'),
    ('shipment_execution_integrity','مطابقة تنفيذ أرجل الشحنة المسلمة'),
    ('equipment_cost_integrity','مطابقة تكاليف المعدات مع مصادر الأستاذ'),
    ('equipment_capacity_integrity','مطابقة ساعات الإنتاج مع الإتاحة المعتمدة'),
    ('credit_aged90','ذمم مدينة غير مسواة متأخرة أكثر من 90 يومًا'),
    ('collection_overdue','ملفات متابعة التحصيل المتأخرة'),
    ('sale_nonpositive','سطور البيع المؤكدة ذات قيمة صافية غير موجبة'),
    ('stock_overreserved','حجز مخزون يتجاوز رصيد الموقع'),
    ('environment_unreviewed','تقييم مخاطر بيئية تجاوز موعد المراجعة'),
]
LIMIT=5000
MAX_EXCEPTIONS=5000
FINANCE_RULES={r[0] for r in RULES[:8]}|{'credit_note_origin','trip_financial_integrity','equipment_cost_integrity','credit_aged90'}
SNAPSHOTS={'negative_stock','receivable_overdue','asset_serial_duplicate','credit_aged90','collection_overdue','stock_overreserved','environment_unreviewed'}

class AuditControl(models.Model):
    _inherit='dmc.audit.control'
    dmc_analysis_rule=fields.Selection(RULES,string='اختبار تحليل البيانات الأصلي')

class VerificationLine(models.Model):
    _inherit='mgmtsystem.verification.line'
    dmc_analysis_rule=fields.Selection(RULES,string='اختبار البيانات المحدد في الخطة',copy=False,readonly=True)
    dmc_analysis_from=fields.Date(string='بداية فترة الاختبار')
    dmc_analysis_to=fields.Date(string='نهاية فترة الاختبار')
    dmc_exception_disposition=fields.Text(string='تقييم إشارات الاستثناء ومبررات القرار')
    dmc_analysis_ids=fields.One2many('dmc.audit.analysis','workpaper_id',string='عمليات التحليل الموثقة')
    @api.model_create_multi
    def create(self,vals_list):
        defaults=self.default_get(['dmc_control_id'])
        vals_list=[dict(defaults,**vals) for vals in vals_list]
        for vals in vals_list:
            if vals.get('dmc_control_id'):
                vals['dmc_analysis_rule']=self.env['dmc.audit.control'].browse(vals['dmc_control_id']).dmc_analysis_rule
        return super().create(vals_list)
    def write(self,vals):
        if ('dmc_analysis_rule' in vals or ({'dmc_analysis_from','dmc_analysis_to','dmc_exception_disposition'}.intersection(vals) and any(l.dmc_finding_id for l in self))) and any(l.audit_id.dmc_process_id for l in self):
            raise AccessError('قاعدة التحليل مثبتة ضمن الخطة ولا تعدل مباشرة.')
        return super().write(vals)
    def _dmc_validate_result(self,require_finding=True):
        super()._dmc_validate_result(require_finding)
        if self.dmc_analysis_rule and self.dmc_result!='na':
            run=self.dmc_analysis_ids.filtered(lambda r:r.date_from==self.dmc_analysis_from and r.date_to==self.dmc_analysis_to)[:1]
            if not run or run.analysis_status=='no_data' or self.dmc_evidence_ref!=run.name or self.dmc_population!=run.population or self.dmc_sample!=run.population:
                raise ValidationError('اختبر مجتمع البيانات الأصلي للفترة واربط نتيجة التحليل؛ لا تعتمد نتائج دون بيانات.')
            if run.exception_count and not self.dmc_exception_disposition:
                raise ValidationError('فسّر إشارات الاستثناء ودوّن مبررات القرار قبل تقديم ورقة العمل.')
    def action_dmc_run_analysis(self):
        self.ensure_one();self.check_access('write');self._dmc_guard();lock(self.audit_id)
        if self.audit_id.dmc_stage!='fieldwork' or not self.dmc_analysis_rule:
            raise ValidationError('شغّل تحليلًا محددًا خلال العمل الميداني.')
        if not self.dmc_analysis_from or not self.dmc_analysis_to or self.dmc_analysis_from>self.dmc_analysis_to or self.dmc_analysis_to>fields.Date.context_today(self) or (self.dmc_analysis_to-self.dmc_analysis_from).days>366:
            raise ValidationError('حدد فترة تاريخية صحيحة لا تتجاوز سنة.')
        if self.dmc_finding_id:
            raise AccessError('بعد إصدار الملاحظة، تُتابع من سجل عدم المطابقة.')
        engine=ControlEngine(self)
        source, scope, count, exceptions=engine.execute()
        run=self.env['dmc.audit.analysis']._create_result(self,source,scope,count,exceptions)
        # Populate objectively measured counts, but the auditor must interpret the signals.
        super(VerificationLine,self).write({'dmc_population':count,'dmc_sample':count,'dmc_evidence_ref':run.name})
        return {'type':'ir.actions.act_window','name':'نتائج تحليل الرقابة','res_model':run._name,'res_id':run.id,'view_mode':'form','target':'current'}

class Analysis(models.Model):
    _name='dmc.audit.analysis'
    _description='نتيجة تحليل البيانات الرقابية'
    _order='id desc'
    name=fields.Char(required=True,readonly=True,string='مرجع التحليل')
    workpaper_id=fields.Many2one('mgmtsystem.verification.line',required=True,ondelete='restrict',index=True,string='ورقة العمل')
    audit_id=fields.Many2one(related='workpaper_id.audit_id',store=True,index=True,string='مهمة التدقيق')
    company_id=fields.Many2one(related='workpaper_id.company_id',store=True,index=True,string='الشركة')
    rule=fields.Selection(RULES,required=True,readonly=True,string='القاعدة')
    date_from=fields.Date(required=True,readonly=True,string='من تاريخ')
    date_to=fields.Date(required=True,readonly=True,string='إلى تاريخ')
    source=fields.Char(required=True,readonly=True,string='نموذج مصدر Odoo')
    scope=fields.Text(required=True,readonly=True,string='نطاق التحليل والاستثناءات')
    run_at=fields.Datetime(required=True,readonly=True,string='وقت التنفيذ')
    run_by=fields.Many2one('res.users',required=True,readonly=True,string='المدقق المنفذ')
    population=fields.Integer(readonly=True,string='عدد السجلات المفحوصة')
    exception_count=fields.Integer(readonly=True,string='عدد إشارات الاستثناء')
    analysis_status=fields.Selection([('no_data','لا بيانات'),('clean','لا إشارات وفق القاعدة'),('signals','إشارات تتطلب مراجعة')],required=True,readonly=True,string='نتيجة التحليل')
    line_ids=fields.One2many('dmc.audit.analysis.line','analysis_id',readonly=True,string='إشارات الاستثناء')
    @api.model_create_multi
    def create(self,vals):
        raise AccessError('تُنشأ نتيجة التحليل فقط بواسطة تنفيذ القاعدة المبرمجة.')
    @api.model
    def _create_result(self,wp,source,scope,count,exceptions):
        wp._dmc_guard()
        wp.audit_id._dmc_require_assigned()
        if count<0 or len(exceptions)>count or len(exceptions)>MAX_EXCEPTIONS:
            raise ValidationError('حجم التحليل غير صالح أو كبير؛ قسّم الفترة.')
        result=super(Analysis,self).create({'name':self.env['ir.sequence'].next_by_code('dmc.audit.analysis') or 'ANALYSIS','workpaper_id':wp.id,'rule':wp.dmc_analysis_rule,'source':source,'scope':scope,'date_from':wp.dmc_analysis_from,'date_to':wp.dmc_analysis_to,'run_at':fields.Datetime.now(),'run_by':self.env.uid,'population':count,'exception_count':len(exceptions),'analysis_status':'no_data' if count==0 else 'signals' if exceptions else 'clean'})
        line_model=self.env['dmc.audit.analysis.line']
        for vals in exceptions: vals['analysis_id']=result.id
        if exceptions:super(AnalysisLine,line_model).create(exceptions)
        return result
    def write(self,vals):
        raise AccessError('نتائج التحليل لا تعدل؛ شغّل تحليلًا جديدًا عند الحاجة.')
    def unlink(self):
        raise AccessError('نتائج التحليل محفوظة كأدلة تدقيق.')

class AnalysisLine(models.Model):
    _name='dmc.audit.analysis.line'
    _description='معاملة تستوجب المراجعة'
    _order='id'
    analysis_id=fields.Many2one('dmc.audit.analysis',required=True,ondelete='restrict',index=True)
    company_id=fields.Many2one(related='analysis_id.company_id',store=True,index=True)
    record_model=fields.Char(required=True,readonly=True,string='النموذج')
    record_id=fields.Integer(required=True,readonly=True,string='معرف السجل')
    reference=fields.Char(required=True,readonly=True,string='مرجع المعاملة')
    signal=fields.Char(required=True,readonly=True,string='الإشارة الرقابية')
    amount=fields.Monetary(readonly=True,string='المبلغ بعملة الشركة')
    amount_available=fields.Boolean(readonly=True,string='مبلغ متاح')
    currency_id=fields.Many2one(related='company_id.currency_id')
    @api.model_create_multi
    def create(self,vals):
        raise AccessError('إشارات التحليل لا تُنشأ يدويًا.')
    def write(self,vals):raise AccessError('إشارات التحليل محمية.')
    def unlink(self):raise AccessError('إشارات التحليل محفوظة.')
    def action_open_source(self):
        self.ensure_one();self.check_access('read')
        if self.record_model not in ('account.move','account.move.line','account.payment','account.bank.statement.line','purchase.order.line','sale.order.line','stock.quant','mrp.production','maintenance.equipment','mg.transport.trip','mg.shipment','equipment.operation.cost','equipment.operation.log','dmc.collection.case','dmc.audit.risk'):
            raise AccessError('نموذج المصدر غير مصرح.')
        if self.record_model not in self.env:raise ValidationError('التطبيق المصدر غير مثبت حاليًا.')
        rec=self.env[self.record_model].browse(self.record_id).exists()
        if not rec:raise ValidationError('السجل غير متاح.')
        rec.check_access('read')
        if rec.company_id!=self.company_id:raise AccessError('السجل يتبع شركة مختلفة.')
        return {'type':'ir.actions.act_window','res_model':self.record_model,'res_id':self.record_id,'view_mode':'form','target':'current'}

class ControlEngine:
    """Read-only ORM rules. A signal is an item to investigate, not a finding."""
    def __init__(self,wp):
        self.wp=wp; self.company=wp.company_id;self.env=wp.env;self.rule=wp.dmc_analysis_rule
        self.first=wp.dmc_analysis_from; self.last=wp.dmc_analysis_to;self.today=fields.Date.context_today(wp)
    def model(self,name,group=None):
        if name not in self.env:
            raise ValidationError('التطبيق المصدر غير مثبت؛ استخدم أدلة موثقة إلى حين الربط.')
        if group and not self.env.user.has_group(group):
            raise AccessError('صلاحية قراءة المصدر الأصلي مطلوبة؛ لا يتم تجاوزها.')
        return self.env[name].with_company(self.company)
    def rows(self,name,domain,group=None):
        m=self.model(name,group)
        rows=m.search([('company_id','=',self.company.id)]+domain,order='id',limit=LIMIT+1)
        if len(rows)>LIMIT:
            raise ValidationError('يتجاوز المجال 5000 سجل؛ قسّم الفترة حتى تفحص المجتمع كاملًا.')
        return rows
    def dates(self,field):
        return [(field,'>=',self.first),(field,'<=',self.last)]
    def dt_dates(self,field):
        from datetime import datetime,time,timedelta
        import pytz
        # User timezone is part of scope; actual DB timestamps are UTC.
        tz=pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        start=tz.localize(datetime.combine(self.first,time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        end=tz.localize(datetime.combine(self.last+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return [(field,'>=',start),(field,'<',end)]
    def item(self,rec,reason,amount=None):
        return {'record_model':rec._name,'record_id':rec.id,'reference':rec.display_name,'signal':reason,'amount_available':amount is not None,'amount':amount or 0}
    def execute(self):
        k=self.rule
        if k in FINANCE_RULES and not self.env.user.has_group('account.group_account_readonly'):
            raise AccessError('يتطلب التحليل صلاحية قراءة المحاسبة الأصلية.')
        if k in SNAPSHOTS and self.last!=self.today:
            raise ValidationError('هذه لقطة آنية؛ حدد نهاية الفترة بتاريخ اليوم.')
        if k in ('journal_reference','journal_balance','bill_reference','duplicate_bill','sales_invoice_link','credit_note_origin'):
            domain=[('state','=','posted')]+self.dates('date')
            if k=='journal_reference':domain += [('move_type','=','entry'),('journal_id.type','=','general')]
            elif k in ('bill_reference','duplicate_bill'):domain += [('move_type','=','in_invoice')]
            elif k=='sales_invoice_link':domain += [('move_type','=','out_invoice')]
            elif k=='credit_note_origin':domain += [('move_type','in',['out_refund','in_refund'])]
            rows=self.rows('account.move',domain)
            out=[]
            if k=='duplicate_bill':
                groups=defaultdict(list)
                for r in rows:
                    if r.ref and r.partner_id:groups[(r.partner_id.commercial_partner_id.id,r.ref.strip().casefold())].append(r)
                out=[self.item(r,'مرجع مورد مكرر داخل الفترة؛ تحقق من أن المستند ليس دفعة مختلفة.',abs(r.amount_total_signed)) for members in groups.values() if len(members)>1 for r in members]
                scope='فواتير موردين مرحلة في الفترة؛ مطابقة الطرف التجاري والمرجع بعد إزالة المسافات الطرفية. لا تثبت الاحتيال أو التكرار خارج الفترة.'
            elif k=='journal_balance':
                for r in rows:
                    balance=sum(r.line_ids.mapped('balance'))
                    if not self.company.currency_id.is_zero(balance):out.append(self.item(r,'صافي قيد مرحل غير صفري',balance))
                scope='كل القيود المرحلة في التاريخ المحدد؛ صافي المدين والدائن بعملة الشركة. لا يحل محل مطابقة الدفاتر المساعدة.'
            else:
                for r in rows:
                    if k=='journal_reference' and not r.ref:out.append(self.item(r,'قيد يومية عامة دون مرجع؛ يمكن أن يكون قيدًا نظاميًا مشروعًا.'))
                    elif k=='bill_reference' and not r.ref:out.append(self.item(r,'فاتورة مورد دون رقم مستند خارجي',abs(r.amount_total_signed)))
                    elif k=='sales_invoice_link' and not r.invoice_line_ids.sale_line_ids:out.append(self.item(r,'لا يوجد ربط بسطر أمر بيع؛ تحقق من مشروعية الفاتورة المباشرة.',abs(r.amount_total_signed)))
                    elif k=='credit_note_origin' and not r.reversed_entry_id:out.append(self.item(r,'إشعار دائن دون ربط بعكس مستند؛ راجع المبرر.',abs(r.amount_total_signed)))
                scope='كل مستندات النوع المحدد والمرحلة خلال الفترة؛ إنذار استثنائي لا يعني عدم مطابقة نهائية.'
            return 'account.move',scope,len(rows),out
        if k=='vendor_payment_link':
            rows=self.rows('account.payment',[('payment_type','=','outbound'),('partner_type','=','supplier'),('state','in',['paid','in_process'])]+self.dates('date'))
            out=[self.item(r,'دفعة مورد دون فاتورة مرتبطة؛ قد تكون دفعة مقدمة مشروعة.',abs(r.amount_company_currency_signed)) for r in rows if not (r.invoice_ids|r.reconciled_bill_ids)]
            return 'account.payment','دفعات الموردين في الفترة؛ حالة الربط وقت التشغيل وليست إعادة بناء الحالة التاريخية.',len(rows),out
        if k=='unreconciled_bank':
            rows=self.rows('account.bank.statement.line',self.dates('date'))
            out=[self.item(r,'حركة بنكية غير مسوّاة عند الفحص') for r in rows if not r.is_reconciled]
            return 'account.bank.statement.line','حركات كشف البنك في الفترة؛ حالة التسوية الحالية.',len(rows),out
        if k=='receivable_overdue':
            rows=self.rows('account.move.line',[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','>',0),('date','<=',self.today)])
            out=[self.item(r,'ذمة مدينة موجبة مستحقة وغير مسوّاة',r.amount_residual) for r in rows if r.date_maturity and r.date_maturity<self.today]
            return 'account.move.line','لقطة الذمم المفتوحة الحالية فقط؛ لا تصافي الأرصدة الدائنة ولا تمثل رصيدًا تاريخيًا.',len(rows),out
        if k=='credit_aged90':
            from datetime import timedelta
            rows=self.rows('account.move.line',[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','>',0),('date','<=',self.today)])
            out=[self.item(r,'ذمة متأخرة أكثر من 90 يومًا؛ راجع التحصيل والجدارة الائتمانية',r.amount_residual) for r in rows if r.date_maturity and r.date_maturity<self.today-timedelta(days=90)]
            return 'account.move.line','لقطة التعرض الموجب المرحل؛ الإشارة لا تمثل احتساب خسارة ائتمانية متوقعة.',len(rows),out
        if k=='collection_overdue':
            rows=self.rows('dmc.collection.case',[('state','!=','closed')],'account.group_account_manager')
            out=[self.item(r,'متابعة مستحقة لم تستكمل؛ راجع المسؤول والأدلة') for r in rows if r.next_followup<self.today]
            return 'dmc.collection.case','ملفات المتابعة المفتوحة الحالية؛ تحقق من الأدلة والسداد في المصدر الأصلي.',len(rows),out
        if k=='sale_nonpositive':
            rows=self.rows('sale.order.line',[('order_id.state','=','sale'),('display_type','=',False),('product_uom_qty','>',0)]+self.dt_dates('order_id.date_order'),'sales_team.group_sale_manager')
            out=[self.item(r,'سطر بيع مؤكد بقيمة صفرية أو سالبة قبل الضريبة؛ تحقق من الاعتماد') for r in rows if r.price_subtotal<=0]
            return 'sale.order.line','سطور أوامر البيع المؤكدة للفترة؛ العروض المجانية المعتمدة قد تكون مشروعة.',len(rows),out
        if k=='stock_overreserved':
            rows=self.rows('stock.quant',[('location_id.usage','=','internal'),('owner_id','=',False)],'stock.group_stock_user')
            out=[self.item(r,'الحجز يتجاوز رصيد الكمية في الموقع') for r in rows if r.reserved_quantity>0 and float_compare(r.reserved_quantity,r.quantity,precision_rounding=r.product_id.uom_id.rounding)>0]
            return 'stock.quant','لقطة السجلات الداخلية المملوكة؛ لا تجمع وحدات قياس مختلفة.',len(rows),out
        if k=='environment_unreviewed':
            rows=self.rows('dmc.audit.risk',[('state','=','approved'),('dmc_risk_category','=','environment')])
            out=[self.item(r,'تقييم خطر بيئي معتمد لم يراجع في الموعد') for r in rows if r.review_due<self.today]
            return 'dmc.audit.risk','تقييمات البيئة المعتمدة فقط، لا إثبات مطابقة تشريعية.',len(rows),out
        if k=='purchase_overreceipt':
            rows=self.rows('purchase.order.line',[('order_id.state','=','purchase'),('display_type','=',False)]+self.dt_dates('order_id.date_approve'),'purchase.group_purchase_manager')
            out=[self.item(r,'كمية الاستلام تجاوزت كمية الطلب؛ راجع السماح المعتمد') for r in rows if r.product_uom_id and float_compare(r.qty_received,r.product_qty,precision_rounding=r.product_uom_id.rounding)>0]
            return 'purchase.order.line','أوامر شراء مؤكدة في الفترة؛ الكمية المستلمة الحالية بوحدة السطر. الاستثناء قد يكون مقبولًا.',len(rows),out
        if k=='bill_vs_receipt':
            if not self.env.user.has_group('account.group_account_readonly'):
                raise AccessError('قراءة المحاسبة مطلوبة إلى جانب المشتريات.')
            rows=self.rows('purchase.order.line',[('order_id.state','=','purchase'),('display_type','=',False)]+self.dt_dates('order_id.date_approve'),'purchase.group_purchase_manager')
            out=[]
            for r in rows:
                if not r.product_uom_id:continue
                billed=0.0
                for line in r.invoice_lines.filtered(lambda l:l.move_id.state=='posted' and l.move_id.move_type in ('in_invoice','in_refund')):
                    qty=line.product_uom_id._compute_quantity(line.quantity,r.product_uom_id) if line.product_uom_id else line.quantity
                    billed += qty if line.move_id.move_type=='in_invoice' else -qty
                if float_compare(billed,r.qty_received,precision_rounding=r.product_uom_id.rounding)>0:
                    out.append(self.item(r,'صافي الفوترة المرحلة %.3f > الاستلام الحالي %.3f؛ تحقق من شروط الفوترة والمطابقة الثلاثية.'%(billed,r.qty_received)))
            return 'purchase.order.line','أوامر شراء مؤكدة في الفترة؛ صافي كميات فواتير المورد المرحلة ناقص المرتجعات بوحدة السطر مقابل الاستلام الحالي. الفوترة المقدمة المصرح بها قد تكون مشروعة.',len(rows),out
        if k=='sale_overdelivery':
            rows=self.rows('sale.order.line',[('order_id.state','=','sale'),('display_type','=',False)]+self.dt_dates('order_id.date_order'),'sales_team.group_sale_manager')
            out=[self.item(r,'الكمية المسلّمة تجاوزت الكمية المتعاقدة؛ راجع الاستثناء') for r in rows if r.product_uom_id and float_compare(r.qty_delivered,r.product_uom_qty,precision_rounding=r.product_uom_id.rounding)>0]
            return 'sale.order.line','أوامر بيع مؤكدة في الفترة؛ الكمية المسلمة الحالية بوحدة سطر الأمر.',len(rows),out
        if k=='negative_stock':
            rows=self.rows('stock.quant',[('location_id.usage','=','internal')],'stock.group_stock_user')
            out=[self.item(r,'رصيد مخزني سالب للصنف والموقع') for r in rows if float_compare(r.quantity,0,precision_rounding=r.product_id.uom_id.rounding)<0]
            return 'stock.quant','لقطة آنية بالمواقع الداخلية؛ لا تجمع وحدات قياس مختلفة.',len(rows),out
        if k=='manufacturing_output':
            rows=self.rows('mrp.production',[('state','=','done')]+self.dt_dates('date_finished'),'mrp.group_mrp_user')
            if 'qty_produced' not in rows._fields:raise ValidationError('حقل الكمية المنتجة غير متاح في التطبيق المصدر.')
            out=[self.item(r,'أمر إنتاج مكتمل دون كمية إنتاج فعلية؛ راجع التحويل والتسوية.') for r in rows if r.qty_produced<=0]
            return 'mrp.production','أوامر الإنتاج المكتملة خلال الفترة، الكمية بوحدة المنتج.',len(rows),out
        if k=='asset_serial_duplicate':
            rows=self.rows('maintenance.equipment',[('serial_no','!=',False)])
            groups=defaultdict(list)
            for r in rows:
                if r.serial_no.strip():groups[r.serial_no.strip().casefold()].append(r)
            return 'maintenance.equipment','لقطة المعدات المسجلة بنظام الصيانة؛ لا تمثل سجل استثمارات أو تقييم ثروة.',len(rows),[self.item(r,'رقم تسلسلي لمعدة مكرر') for g in groups.values() if len(g)>1 for r in g]
        if k in ('trip_financial_integrity','trip_delivery_integrity'):
            states=['closed'] if k=='trip_financial_integrity' else ['delivered','closed']
            rows=self.rows('mg.transport.trip',[('state','in',states)]+self.dt_dates('actual_end'),'mg_land_transport.group_transport_manager')
            out=[]
            for trip in rows:
                if k=='trip_delivery_integrity':
                    if not trip.load_ids or any(float_compare(sum(load.pod_ids.mapped('delivered_quantity')),load.quantity,precision_digits=6)!=0 or any(p.damaged_quantity>0 for p in load.pod_ids) for load in trip.load_ids):
                        out.append(self.item(trip,'كمية تسليم غير مطابقة أو تلف موثق؛ راجع إثباتات التسليم والإجراءات.'))
                else:
                    move=trip.settlement_move_id
                    linked=move and (move.mg_trip_id==trip or trip in move.line_ids.mg_trip_id)
                    unmatched=not move or move.state!='posted' or not linked
                    for order in trip.load_ids.order_line_id.order_id:
                        inv=order.invoice_id
                        if not inv or inv.state!='posted' or inv.move_type!='out_invoice' or inv.partner_id!=order.partner_id or not (inv.mg_trip_id==trip or trip in inv.line_ids.mg_trip_id or order.shipment_id and (inv.mg_shipment_id==order.shipment_id or order.shipment_id in inv.line_ids.mg_shipment_id)):
                            unmatched=True
                    if unmatched:out.append(self.item(trip,'رحلة مغلقة لا تتطابق مع مستندات التسوية والفوترة المرحلة الحالية.'))
            return 'mg.transport.trip','الرحلات المكتملة ضمن الفترة؛ إثبات التسليم والتسوية الأصلية، الحالة وقت الفحص؛ لا ينشئ قيدًا.',len(rows),out
        if k=='shipment_execution_integrity':
            rows=self.rows('mg.shipment',[('state','=','delivered')]+self.dt_dates('delivered_at'),'mg_logistics_core.group_logistics_manager')
            out=[self.item(r,'شحنة مسلمة دون أرجل تنفيذ فعلية مكتملة أو بتسلسل وقت غير صالح') for r in rows if not r.leg_ids or any(not l.actual_start or not l.actual_end or l.actual_end<l.actual_start for l in r.leg_ids)]
            return 'mg.shipment','الشحنات المسلمة بالفترة، الحركات اللوجستية الأصلية؛ ليست بديلًا عن مطابقة الاستلام المخزني.',len(rows),out
        if k=='equipment_cost_integrity':
            rows=self.rows('equipment.operation.cost',[('state','=','approved'),('basis','=','actual')]+self.dates('date'),'equipment_operations_account.group_finance')
            source_ids=rows.source_line_id.ids
            amounts=self.env['equipment.operation.cost'].with_company(self.company)._read_group([('company_id','=',self.company.id),('state','=','approved'),('basis','=','actual'),('source_line_id','in',source_ids)],['source_line_id'],['allocation_ratio:sum'])
            shares={src.id:value for src,value in amounts}
            out=[]
            for r in rows:
                src=r.source_line_id
                if not src or src.parent_state!='posted' or src.account_id.account_type not in ('expense','expense_depreciation','expense_direct_cost') or shares.get(src.id,0)>1.000001 or not self.company.currency_id.is_zero(r.actual_amount-src.balance*r.allocation_ratio):
                    out.append(self.item(r,'تكلفة فعلية لا تتطابق مع المصدر المرحل أو تجاوزت حصة التخصيص.',r.actual_amount))
            return 'equipment.operation.cost','تكاليف المعدات الفعلية المعتمدة للفترة؛ مجموع نسب التخصيص لكل مصدر مرحل في الشركة.',len(rows),out
        if k=='equipment_capacity_integrity':
            rows=self.rows('equipment.operation.log',[('state','=','approved')]+self.dates('date'),'equipment_operations_management.group_manager')
            cap=self.model('equipment.operation.capacity')
            grouped=rows.grouped(lambda r:(r.equipment_id.id,r.date))
            out=[]
            for (asset,day),logs in grouped.items():
                available=cap.search([('company_id','=',self.company.id),('equipment_id','=',asset),('date','=',day),('state','=','approved')],limit=1)
                if not available or sum(logs.mapped('productive_hours'))>available.available_hours+0.000001:
                    out.extend(self.item(log,'غياب إتاحة معتمدة أو تجاوز ساعات الإنتاج الإتاحة اليومية؛ راجع سجل التشغيل.') for log in logs)
            return 'equipment.operation.log','سجلات التشغيل المعتمدة للفترة مجمعة حسب المعدة واليوم؛ ساعات الإنتاج مقابل الإتاحة المعتمدة.',len(rows),out
        raise ValidationError('قاعدة تحليل غير معرفة.')

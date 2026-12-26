# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
"""Source-backed, independently approved KPI period inputs, not a transaction ledger."""
from math import isfinite
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from .performance import GROUPS, kpi_has_source_access
from .hr_kpi import HR_EVIDENCE_COMPONENTS, HR_EVIDENCE_PERCENTAGES
from .audit import guard_initial_defaults

FINANCE_CODES = {'INV05', 'INV06', 'COL05', 'FIN07'}
PCT_CODES = {'INV04', 'HR04', 'HR05', 'SAL05', 'PUR06', 'TRA04'} | HR_EVIDENCE_PERCENTAGES
APPROVER = 'mgmtsystem.group_mgmtsystem_user_manager'
METRICS = {
    'INV04': ('بنود الجرد المطابقة للتوقع وفق السماحية المعتمدة', 'إجمالي البنود التي جرى عدّها فعليًا'),
    'INV05': ('تكلفة المبيعات الدفترية في الفترة', 'متوسط قيمة المخزون الافتتاحية والختامية'),
    'INV06': ('متوسط قيمة المخزون الافتتاحية والختامية × أيام الفترة', 'تكلفة المبيعات الدفترية في الفترة'),
    'HR04': ('ساعات الغياب غير المخطط دون الإجازات المعتمدة', 'ساعات العمل المجدولة للفترة'),
    'HR05': ('عدد حالات المغادرة في الفترة', 'متوسط تعداد الموظفين في بداية ونهاية الفترة'),
    'SAL05': ('طلبات الفترة المستحقة التي سُلّمت كاملة في الموعد المتفق عليه وقَبِلها العميل', 'كل الطلبات المستحقة خلال الفترة بما فيها المتأخرة وغير المسلمة'),
    'PUR06': ('أوامر المورد المستحقة والمطابقة بالكامل في الكمية والموعد والحالة والمستندات', 'جميع أوامر المورد المستحقة خلال الفترة'),
    'LOG04': ('إجمالي أيام الشحن الفعلية بين المغادرة والوصول', 'عدد الشحنات الواصلة خلال الفترة'),
    'LOG05': ('إجمالي ساعات المكوث من الوصول حتى خروج البضاعة من الميناء', 'عدد عمليات الخروج المكتملة خلال الفترة'),
    'TRA04': ('ساعات التشغيل الإنتاجية للمركبات', 'ساعات الإتاحة التشغيلية لنفس المركبات'),
    'TRA05': ('تكاليف النقل المعتمدة المخصصة للشحنات المقاسة بالطن', 'إجمالي الأطنان المسلمة في تلك الشحنات'),
    'TRA06': ('تكاليف النقل المعتمدة المخصصة للشحنات المقاسة بالمتر المكعب', 'إجمالي الأمتار المكعبة المسلمة في تلك الشحنات'),
    'COL05': ('متوسط الذمم التجارية الافتتاحية والختامية × أيام الفترة', 'صافي الفواتير الآجلة بعملة الشركة شامل الضرائب'),
    'FIN07': ('قيمة المخزون الختامية الدفترية من الحسابات المعتمدة', 'لا ينطبق'),
}
METRICS.update(HR_EVIDENCE_COMPONENTS)

class KPIEvidence(models.Model):
    _name = 'dmc.trade.kpi.evidence'
    _description = 'مصدر معتمد لمؤشر الأداء'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_to desc,id desc'
    _rec_name = 'definition_id'

    company_id = fields.Many2one('res.company', required=True, default=lambda self:self.env.company, index=True, string='الشركة')
    currency_id = fields.Many2one(related='company_id.currency_id', string='عملة الشركة')
    definition_id = fields.Many2one('dmc.trade.kpi.definition', required=True, ondelete='restrict', index=True, string='المؤشر', tracking=True)
    code = fields.Char(related='definition_id.code', store=True, index=True)
    area = fields.Selection(related='definition_id.area', store=True, index=True)
    source_mode = fields.Selection([('operational','تقرير تشغيلي معتمد'),('native','حساب أصلي من المحاسبة')], compute='_compute_definition', string='نوع المصدر')
    numerator_label = fields.Char(compute='_compute_definition', string='تعريف البسط')
    denominator_label = fields.Char(compute='_compute_definition', string='تعريف المقام')
    date_from = fields.Date(required=True, string='بداية الفترة', tracking=True)
    date_to = fields.Date(required=True, string='نهاية الفترة', tracking=True)
    numerator = fields.Float(string='البسط / القيمة الأولية', digits=(20,6))
    denominator = fields.Float(string='المقام', digits=(20,6))
    sample_count = fields.Integer(string='عدد سجلات المصدر المفحوصة', default=0)
    inventory_account_ids = fields.Many2many('account.account', 'dmc_trade_kpi_evidence_inventory_rel', string='حسابات المخزون المعتمدة', groups='account.group_account_manager')
    receivable_account_ids = fields.Many2many('account.account', 'dmc_trade_kpi_evidence_ar_rel', string='حسابات الذمم التجارية المعتمدة', groups='account.group_account_manager')
    credit_term_ids = fields.Many2many('account.payment.term', string='شروط البيع الآجل المعتمدة', groups='account.group_account_manager')
    source_reference = fields.Char(required=True, string='مرجع التقرير أو المستند الأصلي', tracking=True)
    policy_note = fields.Text(required=True, string='نطاق القياس والسياسة والاستبعادات')
    evidence_file = fields.Binary(required=True, attachment=False, string='أدلة المصدر / تقرير الإقفال المعتمد')
    evidence_filename = fields.Char(string='اسم ملف الدليل')
    state = fields.Selection([('draft','مسودة'),('review','بانتظار الاعتماد'),('approved','معتمد'),('rejected','مرفوض')], default='draft', required=True, tracking=True, index=True, copy=False)
    submitted_by = fields.Many2one('res.users', readonly=True, copy=False, string='معدّ القياس')
    approved_by = fields.Many2one('res.users', readonly=True, copy=False, string='المراجع المستقل')
    submitted_at = fields.Datetime(readonly=True, copy=False, string='وقت الإرسال')
    approved_at = fields.Datetime(readonly=True, copy=False, string='وقت الاعتماد')
    result = fields.Float(readonly=True, copy=False, digits=(20,6), string='القيمة المعتمدة')
    rejection_reason = fields.Text(string='سبب الرفض')
    _period = models.Constraint('UNIQUE(company_id, definition_id, date_from, date_to)', 'يوجد مصدر لهذا المؤشر والشركة والفترة. صحح المصدر المرفوض قبل إعادة تقديمه.')
    _protected = {'state','submitted_by','submitted_at','approved_by','approved_at','result'}

    @api.depends('definition_id')
    def _compute_definition(self):
        for r in self:
            r.source_mode = 'native' if r.code in FINANCE_CODES else 'operational'
            r.numerator_label,r.denominator_label = METRICS.get(r.code,('',''))

    def _authorize(self):
        for r in self:
            if r.code not in METRICS or r.definition_id.basis != 'verified':
                raise ValidationError('هذا المؤشر ليس من المؤشرات التي تقبل مصدرًا معتمدًا.')
            if r.company_id not in self.env.companies or not self.env.user.has_group(GROUPS[r.area]):
                raise AccessError('يلزم أن تكون مديرًا للتطبيق المصدر ولديك صلاحية الشركة.')
            if r.area == 'hr' and not kpi_has_source_access(self.env.user, r.definition_id):
                raise AccessError('صلاحية مصادر الموارد البشرية الأصلية مطلوبة.')
            if r.code in FINANCE_CODES and not self.env.user.has_group('account.group_account_manager'):
                raise AccessError('يلزم اختصاص مدير المحاسبة لمراجعة القياس المالي.')

    @api.constrains('company_id','definition_id','date_from','date_to','numerator','denominator','sample_count')
    def _check_period(self):
        self._authorize()
        for r in self:
            if r.date_to < r.date_from or (r.date_to-r.date_from).days > 366 or r.date_to > fields.Date.context_today(r):
                raise ValidationError('الفترة غير صحيحة أو لم تنتهِ بعد.')
            if not isfinite(r.numerator) or not isfinite(r.denominator) or min(r.numerator,r.denominator,r.sample_count)<0:
                raise ValidationError('المكونات يجب أن تكون أرقامًا غير سالبة ومحدودة.')

    def _lock(self):
        if self:
            self.flush_recordset()
            self.env.cr.execute('SELECT id FROM dmc_trade_kpi_evidence WHERE id IN %s ORDER BY id FOR UPDATE',[tuple(self.ids)])
            self.invalidate_recordset()

    @api.model_create_multi
    def create(self, vals_list):
        guard_initial_defaults(self,vals_list,{**dict.fromkeys(self._protected,False),"state":"draft"})
        if any(self._protected.intersection(v) - {'state'} or v.get('state','draft')!='draft' for v in vals_list):
            raise AccessError('لا يجوز إنشاء قياس معتمد مباشرة.')
        records=super().create(vals_list)
        records._authorize()
        return records

    def write(self, vals):
        self.check_access('write')
        self._authorize()
        self._lock()
        if self._protected.intersection(vals):
            raise AccessError('تستخدم أزرار سير العمل فقط لاعتماد القياسات.')
        if any(r.state!='draft' for r in self):
            if set(vals)=={'rejection_reason'} and all(r.state=='review' for r in self) and self.env.user.has_group(APPROVER):
                return super().write(vals)
            raise AccessError('لا يمكن تغيير قياس مقدّم أو معتمد.')
        return super().write(vals)

    def unlink(self):
        self._authorize()
        self._lock()
        if any(r.state!='draft' for r in self):
            raise AccessError('لا يمكن حذف قياس مقدم أو معتمد.')
        return super().unlink()

    def _native_inputs(self):
        self.ensure_one()
        self._authorize()
        ml=self.env['account.move.line'].with_company(self.company_id)
        base=[('company_id','=',self.company_id.id),('parent_state','=','posted')]
        def total(domain, field='balance'):
            value,n=ml._read_group(base+domain,[],[field+':sum','__count'])[0]
            return value or 0.0,n
        def account_balance(accounts,op,day):
            return total([('account_id','in',accounts.ids),('date',op,day)])
        days=(self.date_to-self.date_from).days+1
        if self.code in {'INV05','INV06','FIN07'}:
            accounts=self.inventory_account_ids
            if not accounts or any(self.company_id not in a.company_ids or a.account_type!='asset_current' for a in accounts):
                raise ValidationError('حدد حسابات أصل المخزون الصحيحة التابعة للشركة.')
            closing,n=account_balance(accounts,'<=',self.date_to)
            opening,m=account_balance(accounts,'<',self.date_from)
            if not n or min(opening,closing)<0:
                raise ValidationError('لا توجد أرصدة مخزون دفترية صالحة؛ تحقق من الإقفال.')
            if self.code=='FIN07':
                return closing,1,n
            cost,k=total([('account_id.account_type','=','expense_direct_cost'),('date','>=',self.date_from),('date','<=',self.date_to)])
            avg=(opening+closing)/2
            if not k or cost<=0 or avg<=0:
                raise ValidationError('يلزم متوسط مخزون موجب وتكلفة مبيعات موجبة بعد إقفال الفترة.')
            return (cost,avg,n+m+k) if self.code=='INV05' else (avg*days,cost,n+m+k)
        if self.code=='COL05':
            accounts=self.receivable_account_ids
            if not accounts or not self.credit_term_ids or any(self.company_id not in a.company_ids or a.account_type!='asset_receivable' for a in accounts):
                raise ValidationError('حدد حسابات الذمم التجارية وشروط البيع الآجل التابعة للشركة.')
            opening,m=account_balance(accounts,'<',self.date_from)
            closing,n=account_balance(accounts,'<=',self.date_to)
            moves=self.env['account.move'].with_company(self.company_id)
            vals,k=moves._read_group([('company_id','=',self.company_id.id),('state','=','posted'),('move_type','in',['out_invoice','out_refund']),('invoice_payment_term_id','in',self.credit_term_ids.ids),('date','>=',self.date_from),('date','<=',self.date_to)],[],['amount_total_signed:sum','__count'])[0]
            if not n or not k or min(opening,closing)<0 or not vals or vals<=0:
                raise ValidationError('يتطلب حساب فترة تحصيل معتمدة وأرصدة ذمم وفواتير آجلة موجبة بعد التسوية.')
            return ((opening+closing)/2*days,vals,n+m+k)
        raise ValidationError('المؤشر المالي غير معرّف.')

    def _validated_inputs(self):
        self.ensure_one()
        if not self.source_reference.strip() or not self.policy_note.strip() or not self.evidence_file:
            raise ValidationError('أرفق دليل المصدر، مرجعًا واضحًا، وسياسة القياس.')
        if len(self.evidence_file)>14*1024*1024:
            raise ValidationError('حجم ملف الدليل يتجاوز الحد المسموح.')
        num,den,n=self._native_inputs() if self.code in FINANCE_CODES else (self.numerator,self.denominator,self.sample_count)
        if not all(isfinite(v) for v in (num,den)) or den<=0 or num<0 or n<=0:
            raise ValidationError('يلزم مقام موجب، بسط غير سالب، وعدد حقيقي من سجلات المصدر.')
        if self.code in {'HR22','HR23','HR24','HR26','HR28','HR31','HR32'} and (num!=int(num) or den!=int(den) or n!=int(den)):
            raise ValidationError('يلزم عدد صحيح للبسط والمقام وتطابق عدد سجلات المجتمع مع المقام في مؤشرات التغطية.')
        if self.code == 'HR29' and (n < 10 or den < 10 or den != int(den) or num != int(num) or n != int(den)):
            raise ValidationError('يلزم عشرة مستجيبين فريدين على الأقل وبيانات مجمعة مجهولة الهوية فقط.')
        if self.code in PCT_CODES-{'HR05'} and num>den:
            raise ValidationError('البسط لا يجوز أن يتجاوز المقام لهذا المؤشر.')
        value=num/den*(100 if self.code in PCT_CODES else 1)
        return num,den,n,value

    def action_submit(self):
        self.ensure_one(); self.check_access('write'); self._authorize(); self._lock()
        if self.state!='draft':
            raise UserError('المصدر ليس مسودة.')
        num,den,n,_=self._validated_inputs()
        return super(KPIEvidence,self).write({'numerator':num,'denominator':den,'sample_count':n,'state':'review','submitted_by':self.env.user.id,'submitted_at':fields.Datetime.now()})

    def _ready_review(self):
        self.ensure_one(); self.check_access('write'); self._authorize(); self._lock()
        if self.state!='review':
            raise UserError('المصدر ليس بانتظار الاعتماد.')
        if not self.env.user.has_group(APPROVER) or self.submitted_by==self.env.user:
            raise AccessError('الاعتماد لمستخدم مستقل بصلاحية مدير نظام الإدارة.')

    def action_approve(self):
        self._ready_review()
        num,den,n,value=self._validated_inputs()
        if self.code in FINANCE_CODES and (abs(num-self.numerator)>0.00001 or abs(den-self.denominator)>0.00001 or n!=self.sample_count):
            raise ValidationError('تغيرت السجلات المحاسبية بعد التقديم؛ ارفض المصدر وأعد تقديمه بعد المطابقة.')
        return super(KPIEvidence,self).write({'state':'approved','result':value,'approved_by':self.env.user.id,'approved_at':fields.Datetime.now()})

    def action_reject(self):
        self._ready_review()
        if not self.rejection_reason:
            raise ValidationError('وثّق سبب الرفض.')
        return super(KPIEvidence,self).write({'state':'rejected','approved_by':self.env.user.id,'approved_at':fields.Datetime.now()})

    def action_reset_draft(self):
        self.ensure_one(); self.check_access('write'); self._authorize(); self._lock()
        if self.state!='rejected':
            raise UserError('يمكن إعادة المرفوض فقط.')
        return super(KPIEvidence,self).write({'state':'draft','submitted_by':False,'approved_by':False,'submitted_at':False,'approved_at':False,'result':0})

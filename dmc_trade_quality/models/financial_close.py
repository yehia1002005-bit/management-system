# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from math import isfinite
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock, guard_initial_defaults

CATEGORIES=[('receivable','الذمم المدينة'),('payable','الذمم الدائنة'),('bank','البنوك والنقدية'),('inventory','المخزون'),('asset','الأصول الثابتة'),('other','حساب رقابي آخر')]
TYPES={'receivable':{'asset_receivable'},'payable':{'liability_payable'},'bank':{'asset_cash','liability_credit_card'},'inventory':{'asset_current'},'asset':{'asset_fixed','asset_non_current'}}

class FinancialClose(models.Model):
    _name='dmc.audit.financial.close'
    _description='مصادقة الأرصدة عند الإقفال'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='cutoff desc,id desc'
    name=fields.Char(required=True,string='مرجع المصادقة')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    currency_id=fields.Many2one(related='company_id.currency_id',string='عملة الشركة')
    category=fields.Selection(CATEGORIES,required=True,string='نوع المصادقة')
    cutoff=fields.Date(required=True,string='تاريخ الإقفال')
    account_id=fields.Many2one('account.account',required=True,ondelete='restrict',string='حساب الأستاذ')
    source_ref=fields.Char(required=True,string='مرجع كشف الحساب أو التقرير المساعد')
    source_file=fields.Binary(required=True,attachment=False,string='مستند المصدر المعتمد')
    source_filename=fields.Char(string='اسم مستند المصدر')
    source_amount=fields.Monetary(required=True,string='رصيد المصدر (مدين موجب / دائن سالب)')
    scope=fields.Text(required=True,string='نطاق المصادقة والسياسة')
    ledger_amount=fields.Monetary(readonly=True,copy=False,string='رصيد الأستاذ المرحّل')
    variance=fields.Monetary(readonly=True,copy=False,string='الفرق: الأستاذ ناقص المصدر')
    population=fields.Integer(readonly=True,copy=False,string='عدد بنود القيود المرحلة')
    computed_at=fields.Datetime(readonly=True,copy=False,string='وقت إعادة الاحتساب')
    match_state=fields.Selection([('not_checked','لم يحتسب'),('matched','مطابق'),('difference','فرق يتطلب متابعة'),('no_data','لا قيود مرحلة')],default='not_checked',readonly=True,copy=False,string='نتيجة المصادقة')
    state=fields.Selection([('draft','مسودة'),('review','بانتظار المراجعة'),('approved','مصادقة معتمدة'),('rejected','مرفوض')],default='draft',required=True,tracking=True,copy=False,string='الحالة')
    prepared_by=fields.Many2one('res.users',readonly=True,copy=False,string='معد المصادقة')
    prepared_at=fields.Datetime(readonly=True,copy=False,string='وقت التقديم')
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المراجع المستقل')
    approved_at=fields.Datetime(readonly=True,copy=False,string='وقت الاعتماد')
    difference_reason=fields.Text(string='تحليل الفرق')
    action_owner_id=fields.Many2one('res.users',string='مسؤول المتابعة')
    action_due=fields.Date(string='موعد المتابعة')
    action_ref=fields.Char(string='مرجع الإجراء التصحيحي')
    rejection_reason=fields.Text(string='سبب الرفض')
    _unique=models.Constraint('UNIQUE(company_id,account_id,cutoff,source_ref)','مرجع المصادقة موجود لنفس الحساب والتاريخ.')
    _guard={'state','ledger_amount','variance','population','computed_at','match_state','prepared_by','prepared_at','approved_by','approved_at'}
    def _authorize(self):
        if not self.env.user.has_group('account.group_account_manager'):
            raise AccessError('يلزم اختصاص مدير المحاسبة.')
        if any(r.company_id not in self.env.companies for r in self):raise AccessError('الشركة غير مصرح بها.')
    @api.constrains('company_id','account_id','category','cutoff','source_amount','action_owner_id')
    def _check(self):
        self._authorize()
        for r in self:
            if r.company_id not in r.account_id.company_ids:raise ValidationError('الحساب لا يعود للشركة المحددة.')
            if r.category in TYPES and r.account_id.account_type not in TYPES[r.category]:raise ValidationError('طبيعة الحساب لا توافق نوع المصادقة.')
            if r.cutoff>fields.Date.context_today(r) or not isfinite(r.source_amount):raise ValidationError('تاريخ أو رصيد مصدر غير صالح.')
            if r.action_owner_id and r.company_id not in r.action_owner_id.company_ids:raise ValidationError('مسؤول المتابعة لا يملك صلاحية الشركة.')
    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{**dict.fromkeys(self._guard,False),"state":"draft","match_state":"not_checked"})
        if any(self._guard.intersection(v)-{'state'} or v.get('state','draft')!='draft' for v in vals_list):raise AccessError('لا يجوز إدخال نتيجة مصادقة جاهزة.')
        rs=super().create(vals_list);rs._check();return rs
    def write(self,vals):
        self.check_access('write');lock(self);self._authorize()
        if self._guard.intersection(vals):raise AccessError('حقول النتائج محمية.')
        if any(r.state!='draft' for r in self):
            if set(vals)!={'rejection_reason'} or any(r.state!='review' or r.prepared_by==self.env.user for r in self):
                raise AccessError('لا تعدل المصادقة المقدمة أو المعتمدة.')
        result=super().write(vals)
        if set(vals)&{'company_id','account_id','category','cutoff','source_amount','source_ref','source_file','scope'}:
            super(FinancialClose,self).write({'ledger_amount':0,'variance':0,'population':0,'computed_at':False,'match_state':'not_checked'})
        return result
    def unlink(self):
        self.check_access('unlink');lock(self);self._authorize()
        if any(r.state!='draft' for r in self):raise AccessError('المصادقة المقدمة محفوظة.')
        return super().unlink()
    def _ledger(self):
        self.ensure_one();self._check()
        domain=[('company_id','=',self.company_id.id),('account_id','=',self.account_id.id),('parent_state','=','posted'),('date','<=',self.cutoff)]
        amount,n=self.env['account.move.line'].with_company(self.company_id)._read_group(domain,[],['balance:sum','__count'])[0]
        amount=amount or 0
        variance=self.currency_id.round(amount-self.source_amount)
        state='no_data' if not n else 'matched' if self.currency_id.is_zero(variance) else 'difference'
        return {'ledger_amount':amount,'population':n,'variance':variance,'match_state':state,'computed_at':fields.Datetime.now()}
    def action_compute(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft':raise AccessError('الاحتساب للمسودة فقط.')
        return super(FinancialClose,self).write(self._ledger())
    def action_submit(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft':raise AccessError('قدم المسودة فقط.')
        vals=self._ledger()
        if vals['match_state']=='no_data':raise ValidationError('لا قيود مرحلة؛ تحقق من الحساب وتاريخ الإقفال.')
        if vals['match_state']=='difference' and not all([self.difference_reason,self.action_owner_id,self.action_due,self.action_ref]):
            raise ValidationError('وثق الفرق وحدد المسؤول والموعد ومرجع الإجراء قبل تقديمه.')
        vals.update(state='review',prepared_by=self.env.uid,prepared_at=fields.Datetime.now())
        return super(FinancialClose,self).write(vals)
    def _review(self):
        self.ensure_one();self.check_access('write');lock(self);self._authorize()
        if self.state!='review' or self.prepared_by==self.env.user or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager'):
            raise AccessError('المراجع المستقل يحتاج صلاحية اعتماد التدقيق والمحاسبة.')
    def action_approve(self):
        self._review()
        vals=self._ledger()
        if not self.currency_id.is_zero(vals['ledger_amount']-self.ledger_amount) or vals['population']!=self.population or vals['match_state']!=self.match_state:
            raise ValidationError('تغير الأستاذ منذ تقديم المصادقة؛ ارفضها وأعد الفحص قبل الاعتماد.')
        return super(FinancialClose,self).write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_reject(self):
        self._review()
        if not self.rejection_reason:raise ValidationError('سجل سبب الرفض.')
        return super(FinancialClose,self).write({'state':'rejected','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_reset(self):
        self.ensure_one();self.check_access('write');lock(self);self._authorize()
        if self.state!='rejected' or self.prepared_by!=self.env.user:raise AccessError('إعادة المصادقة المرفوضة لمعدها فقط.')
        return super(FinancialClose,self).write({'state':'draft','prepared_by':False,'prepared_at':False,'approved_by':False,'approved_at':False,'rejection_reason':False,'match_state':'not_checked','computed_at':False,'ledger_amount':0,'variance':0,'population':0})

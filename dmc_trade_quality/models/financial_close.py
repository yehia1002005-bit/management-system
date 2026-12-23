# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from math import isfinite
from decimal import Decimal
from hashlib import sha256
import json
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
    ledger_fingerprint=fields.Char(readonly=True,copy=False,string='بصمة بنود الأستاذ عند القطع')
    retest_of_id=fields.Many2one('dmc.audit.financial.close',ondelete='restrict',copy=False,index=True,
        string='المصادقة الأصلية ذات الفرق')
    retest_ids=fields.One2many('dmc.audit.financial.close','retest_of_id',readonly=True,string='إعادات الاختبار')
    remediation_retest_id=fields.Many2one('dmc.audit.financial.close',ondelete='restrict',readonly=True,copy=False,
        string='إعادة الاختبار المعتمدة التي أغلقت الفرق')
    remediation_closed_at=fields.Datetime(readonly=True,copy=False,string='تاريخ إغلاق الفرق')
    remediation_closed_by=fields.Many2one('res.users',readonly=True,copy=False,string='معتمد معالجة الفرق')
    _unique=models.Constraint('UNIQUE(company_id,account_id,cutoff,source_ref)','مرجع المصادقة موجود لنفس الحساب والتاريخ.')
    _guard={'state','ledger_amount','variance','population','computed_at','match_state','prepared_by','prepared_at','approved_by','approved_at','ledger_fingerprint','remediation_retest_id','remediation_closed_at','remediation_closed_by'}
    def _authorize(self):
        if not self.env.user.has_group('account.group_account_manager'):
            raise AccessError('يلزم اختصاص مدير المحاسبة.')
        if any(r.company_id not in self.env.companies for r in self):raise AccessError('الشركة غير مصرح بها.')
    @api.constrains('company_id','account_id','category','cutoff','source_amount','action_owner_id','retest_of_id')
    def _check(self):
        self._authorize()
        for r in self:
            if r.company_id not in r.account_id.company_ids:raise ValidationError('الحساب لا يعود للشركة المحددة.')
            if r.category in TYPES and r.account_id.account_type not in TYPES[r.category]:raise ValidationError('طبيعة الحساب لا توافق نوع المصادقة.')
            if r.cutoff>fields.Date.context_today(r) or not isfinite(r.source_amount):raise ValidationError('تاريخ أو رصيد مصدر غير صالح.')
            if r.action_owner_id and r.company_id not in r.action_owner_id.company_ids:raise ValidationError('مسؤول المتابعة لا يملك صلاحية الشركة.')
            original=r.retest_of_id
            if original and (original==r or original.retest_of_id or original.state!='approved' or original.match_state!='difference' or
                    (r.company_id,r.account_id,r.category,r.cutoff)!=(original.company_id,original.account_id,original.category,original.cutoff)):
                raise ValidationError('إعادة الاختبار ترتبط بمصادقة فرق معتمد لنفس الشركة والحساب والتاريخ والفئة.')
    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{**dict.fromkeys(self._guard,False),"state":"draft","match_state":"not_checked"})
        if any(self._guard.intersection(v)-{'state'} or v.get('state','draft')!='draft' for v in vals_list):raise AccessError('لا يجوز إدخال نتيجة مصادقة جاهزة.')
        defaults=self.default_get(['retest_of_id'])
        original_ids=sorted({v.get('retest_of_id',defaults.get('retest_of_id')) for v in vals_list
                             if v.get('retest_of_id',defaults.get('retest_of_id'))})
        originals=self.browse(original_ids)
        originals.check_access('read');lock(originals);originals.check_access('read')
        if any(o.remediation_closed_at for o in originals):raise AccessError('الفرق مغلق بالفعل.')
        for original in originals:
            requested=sum(1 for v in vals_list if v.get('retest_of_id',defaults.get('retest_of_id'))==original.id)
            if requested>1 or original.retest_ids.filtered(lambda r:r.state in ('draft','review','rejected')):
                raise ValidationError('توجد إعادة اختبار مفتوحة؛ استكملها أو أعد المسودة المرفوضة.')
        rs=super().create(vals_list);rs._check();return rs
    def write(self,vals):
        self.check_access('write');lock(self);self._authorize()
        if self._guard.intersection(vals) or 'retest_of_id' in vals:raise AccessError('حقول النتائج ومرجع إعادة الاختبار محمية.')
        if any(r.state!='draft' for r in self):
            if set(vals)!={'rejection_reason'} or any(r.state!='review' or r.prepared_by==self.env.user for r in self):
                raise AccessError('لا تعدل المصادقة المقدمة أو المعتمدة.')
        result=super().write(vals)
        if set(vals)&{'company_id','account_id','category','cutoff','source_amount','source_ref','source_file','scope'}:
            super(FinancialClose,self).write({'ledger_amount':0,'variance':0,'population':0,'computed_at':False,'match_state':'not_checked','ledger_fingerprint':False})
        return result
    def unlink(self):
        self.check_access('unlink');lock(self);self._authorize()
        if any(r.state!='draft' for r in self):raise AccessError('المصادقة المقدمة محفوظة.')
        return super().unlink()
    def _ledger(self):
        self.ensure_one();self._check()
        domain=[('company_id','=',self.company_id.id),('account_id','=',self.account_id.id),('parent_state','=','posted'),('date','<=',self.cutoff)]
        # Hash the actual authorised ledger rows, not just their sum/count.
        # Exclude residual/write_date: a later legitimate reconciliation does
        # not change the accounting entry at the historical cutoff.
        ledger=self.env['account.move.line'].with_company(self.company_id)
        fields_to_read=['date','move_id','account_id','partner_id','currency_id','balance','debit','credit','amount_currency']
        digest=sha256();amount=Decimal('0');n=0;last_id=0
        while True:
            rows=ledger.search_fetch(domain+[('id','>',last_id)],fields_to_read,order='id',limit=1000)
            if not rows:break
            for line in rows:
                amount+=Decimal(str(line.balance));n+=1
                payload=[line.id,str(line.date),line.move_id.id,line.account_id.id,line.partner_id.id,
                         line.currency_id.id,str(line.balance),str(line.debit),str(line.credit),str(line.amount_currency)]
                digest.update(json.dumps(payload,separators=(',',':')).encode()+b'\n')
            last_id=rows[-1].id
        amount=float(amount)
        variance=self.currency_id.round(amount-self.source_amount)
        state='no_data' if not n else 'matched' if self.currency_id.is_zero(variance) else 'difference'
        return {'ledger_amount':amount,'population':n,'variance':variance,'match_state':state,'computed_at':fields.Datetime.now(),'ledger_fingerprint':digest.hexdigest()}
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
        if (not self.ledger_fingerprint or vals['ledger_fingerprint']!=self.ledger_fingerprint or
                not self.currency_id.is_zero(vals['ledger_amount']-self.ledger_amount) or vals['population']!=self.population or vals['match_state']!=self.match_state):
            raise ValidationError('تغير الأستاذ منذ تقديم المصادقة؛ ارفضها وأعد الفحص قبل الاعتماد.')
        return super(FinancialClose,self).write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_reject(self):
        self._review()
        if not self.rejection_reason:raise ValidationError('سجل سبب الرفض.')
        return super(FinancialClose,self).write({'state':'rejected','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def action_reset(self):
        self.ensure_one();self.check_access('write');lock(self);self._authorize()
        if self.state!='rejected' or self.prepared_by!=self.env.user:raise AccessError('إعادة المصادقة المرفوضة لمعدها فقط.')
        return super(FinancialClose,self).write({'state':'draft','prepared_by':False,'prepared_at':False,'approved_by':False,'approved_at':False,'rejection_reason':False,'match_state':'not_checked','computed_at':False,'ledger_amount':0,'variance':0,'population':0,'ledger_fingerprint':False})


    def action_start_retest(self):
        self.ensure_one();self.check_access('read');self._authorize();lock(self)
        if self.retest_of_id or self.state!='approved' or self.match_state!='difference' or self.remediation_closed_at:
            raise ValidationError('إعادة الاختبار لفرق معتمد مفتوح فقط.')
        if self.retest_ids.filtered(lambda r:r.state in ('draft','review','rejected')):
            raise ValidationError('توجد إعادة اختبار مفتوحة بالفعل؛ استكمله من التبويب المرتبط.')
        return {'type':'ir.actions.act_window','name':'إعادة اختبار فرق المصادقة',
                'res_model':self._name,'view_mode':'form',
                'views':[(self.env.ref('dmc_trade_quality.dmc_financial_close_form').id,'form')],
                'target':'current','context':{'default_retest_of_id':self.id,'default_company_id':self.company_id.id,
                    'default_account_id':self.account_id.id,'default_category':self.category,'default_cutoff':self.cutoff}}

    def action_close_difference(self):
        self.ensure_one();self.check_access('write');self._authorize()
        # Acquire parent before selecting retest; create/retest links lock the same parent.
        lock(self)
        if self.retest_of_id or self.state!='approved' or self.match_state!='difference' or self.remediation_closed_at:
            raise AccessError('إغلاق الفرق لمصادقة فرق معتمدة ومفتوحة فقط.')
        if not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager') or self.prepared_by==self.env.user:
            raise AccessError('إغلاق الفرق يتطلب مراجعة مستقلة.')
        retest=self.retest_ids.filtered(lambda r:r.state=='approved' and r.match_state=='matched').sorted(
            lambda r:(r.approved_at,r.id),reverse=True)[:1]
        if not retest:raise ValidationError('يلزم إعادة اختبار مطابقة ومعتمدة بمستند مستقل قبل الإغلاق.')
        retest.check_access('read');lock(retest);retest._check()
        if self.env.user==retest.prepared_by:
            raise AccessError('لا يغلق معد إعادة الاختبار الفرق بنفسه.')
        if not retest.ledger_fingerprint or retest._ledger()['ledger_fingerprint']!=retest.ledger_fingerprint:
            raise ValidationError('تغيرت بنود الأستاذ منذ اعتماد إعادة الاختبار. أجرِ إعادة اختبار جديدة.')
        return super(FinancialClose,self).write({'remediation_retest_id':retest.id,
                    'remediation_closed_at':fields.Datetime.now(),'remediation_closed_by':self.env.uid})


class FinancialCloseCoveragePolicy(models.Model):
    _name='dmc.financial.close.policy'
    _description='سياسة حسابات الإقفال المطلوبة'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='effective_from desc,id desc'
    name=fields.Char(required=True,string='مرجع سياسة الإقفال')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    effective_from=fields.Date(required=True,default=fields.Date.context_today,string='تاريخ بدء التطبيق')
    account_ids=fields.Many2many('account.account','dmc_fin_close_policy_account_rel','policy_id','account_id',
        required=True,string='الحسابات المطلوب توثيقها')
    basis=fields.Text(required=True,string='نطاق الحسابات ومبرر الاختيار')
    state=fields.Selection([('draft','مسودة'),('approved','معتمدة')],default='draft',required=True,tracking=True)
    prepared_by=fields.Many2one('res.users',default=lambda s:s.env.user,required=True,readonly=True,copy=False)
    approved_by=fields.Many2one('res.users',readonly=True,copy=False)
    approved_at=fields.Datetime(readonly=True,copy=False)
    _unique=models.Constraint('UNIQUE(company_id,effective_from)','توجد سياسة لنفس الشركة وتاريخ السريان.')
    _protected={'state','prepared_by','approved_by','approved_at'}

    def _authorize(self):
        if not self.env.user.has_group('account.group_account_manager') or any(r.company_id not in self.env.companies for r in self):
            raise AccessError('سياسة الإقفال لمدير محاسبة الشركة المصرح بها.')

    @api.constrains('company_id','account_ids')
    def _check_accounts(self):
        self._authorize()
        for r in self:
            if not r.account_ids or any(r.company_id not in a.company_ids for a in r.account_ids):
                raise ValidationError('حدد حسابات صحيحة للشركة نفسها.')

    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{'state':'draft','prepared_by':self.env.uid,'approved_by':False,'approved_at':False})
        if any(self._protected.intersection(v)-{'state'} or v.get('state','draft')!='draft' for v in vals_list):
            raise AccessError('لا تنشئ سياسة إقفال معتمدة مباشرة.')
        records=super().create(vals_list);records._check_accounts();return records

    def write(self,vals):
        self.check_access('write');self._authorize();lock(self)
        if self._protected.intersection(vals) or any(r.state!='draft' for r in self):
            raise AccessError('السياسة المعتمدة محفوظة؛ أنشئ سياسة بتاريخ سريان جديد.')
        result=super().write(vals);self._check_accounts();return result

    def unlink(self):
        self.check_access('unlink');self._authorize();lock(self)
        if any(r.state!='draft' for r in self):raise AccessError('السياسة المعتمدة محفوظة.')
        return super().unlink()

    def action_approve(self):
        self.ensure_one();self.check_access('write');lock(self);self._check_accounts()
        if self.state!='draft' or self.prepared_by==self.env.user or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager'):
            raise AccessError('اعتماد سياسة الإقفال يحتاج مراجعًا مستقلاً من المحاسبة والرقابة.')
        return super(FinancialCloseCoveragePolicy,self).write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})


class FinancialCloseCoverage(models.TransientModel):
    _name='dmc.financial.close.coverage'
    _description='تغطية الإقفال للحسابات المطلوبة'
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,string='الشركة')
    cutoff=fields.Date(required=True,default=fields.Date.context_today,string='تاريخ القطع')
    policy_id=fields.Many2one('dmc.financial.close.policy',compute='_compute_coverage',string='السياسة السارية')
    required_count=fields.Integer(compute='_compute_coverage',string='الحسابات المطلوبة')
    documented_count=fields.Integer(compute='_compute_coverage',string='الحسابات ذات مصادقة موثقة مطابقة')
    coverage_label=fields.Char(compute='_compute_coverage',string='تغطية الوثائق')
    missing_account_ids=fields.Many2many('account.account',compute='_compute_coverage',string='الحسابات المتبقية')
    @api.depends('company_id','cutoff')
    def _compute_coverage(self):
        for r in self:
            r.policy_id=False;r.required_count=0;r.documented_count=0;r.coverage_label='—';r.missing_account_ids=False
            if not r.company_id or r.company_id not in r.env.companies or not r.cutoff or not r.env.user.has_group('account.group_account_manager'):
                continue
            policy=r.env['dmc.financial.close.policy'].search([('company_id','=',r.company_id.id),('state','=','approved'),
                       ('effective_from','<=',r.cutoff)],order='effective_from desc,id desc',limit=1)
            if not policy:continue
            required=policy.account_ids
            closes=r.env['dmc.audit.financial.close'].search([('company_id','=',r.company_id.id),
                      ('cutoff','=',r.cutoff),('account_id','in',required.ids),('state','=','approved')])
            matched=closes.filtered(lambda c:c.match_state=='matched' and c.ledger_fingerprint).account_id
            unresolved=closes.filtered(lambda c:c.match_state=='difference' and not c.retest_of_id and not c.remediation_closed_at).account_id
            documented=required & (matched-unresolved)
            r.policy_id=policy;r.required_count=len(required);r.documented_count=len(documented)
            r.missing_account_ids=required-documented
            r.coverage_label=f'{100*len(documented)/len(required):.1f}%' if required else '—'
    def action_missing(self):
        self.ensure_one();self.check_access('read')
        if self.company_id not in self.env.companies or not self.env.user.has_group('account.group_account_manager'):
            raise AccessError('الشركة أو صلاحية المحاسبة غير متاحة.')
        self.env['account.account'].check_access('read')
        return {'type':'ir.actions.act_window','name':'الحسابات المطلوب استكمال تغطيتها','res_model':'account.account',
                'view_mode':'list,form','views':[(False,'list'),(False,'form')],'target':'current',
                'domain':[('id','in',self.missing_account_ids.ids)]}

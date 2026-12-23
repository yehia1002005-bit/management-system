# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock, guard_initial_defaults

class CollectionCase(models.Model):
    _name='dmc.collection.case'
    _description='ملف متابعة التحصيل'
    _inherit=['mail.thread','mail.activity.mixin']
    _order='next_followup,date_maturity,id'
    _rec_name='move_line_id'
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    move_line_id=fields.Many2one('account.move.line',required=True,ondelete='restrict',index=True,string='بند الذمة الأصلي',tracking=True)
    move_id=fields.Many2one(related='move_line_id.move_id',string='المستند المصدر')
    partner_id=fields.Many2one(related='move_line_id.partner_id',store=True,index=True,string='العميل')
    date_maturity=fields.Date(related='move_line_id.date_maturity',store=True,string='الاستحقاق')
    currency_id=fields.Many2one(related='company_id.currency_id')
    residual=fields.Monetary(related='move_line_id.amount_residual',string='الرصيد المتبقي بعملة الشركة')
    assigned_id=fields.Many2one('res.users',required=True,default=lambda s:s.env.user,tracking=True,string='مسؤول المتابعة')
    next_followup=fields.Date(required=True,tracking=True,string='موعد المتابعة التالية')
    promise_date=fields.Date(tracking=True,string='موعد السداد الموعود')
    promise_amount=fields.Monetary(tracking=True,string='قيمة الوعد بعملة الشركة')
    note=fields.Text(required=True,tracking=True,string='خطة المتابعة ومرجع إثبات التواصل')
    state=fields.Selection([('open','قيد المتابعة'),('disputed','متنازع عليه'),('review','بانتظار تحقق الإغلاق'),('closed','مغلق بعد التحقق')],required=True,default='open',tracking=True)
    submitted_id=fields.Many2one('res.users',readonly=True,string='مقدم الإغلاق')
    closed_by=fields.Many2one('res.users',readonly=True,string='مراجع الإغلاق')
    closed_at=fields.Datetime(readonly=True,string='تاريخ الإغلاق')
    _unique=models.Constraint('UNIQUE(move_line_id)','يوجد ملف متابعة لهذا البند بالفعل.')
    @api.constrains('company_id','move_line_id','assigned_id','promise_date','promise_amount')
    def _validate(self):
        for r in self:
            line=r.move_line_id
            if r.company_id not in self.env.companies or line.company_id!=r.company_id or r.company_id not in r.assigned_id.company_ids:
                raise AccessError('لا يجوز متابعة ذمة شركة أخرى أو إسنادها لمسؤول غير مخول.')
            if line.parent_state!='posted' or line.account_id.account_type!='asset_receivable' or not line.partner_id or line.balance<=0:
                raise ValidationError('اختر بند ذمة مدينة أصليًا مرحلًا له عميل.')
            if r.promise_amount<0 or bool(r.promise_date)!=bool(r.promise_amount):
                raise ValidationError('حدد تاريخ ومبلغ الوعد معًا أو اتركهما فارغين.')
    @api.model_create_multi
    def create(self,vals_list):
        guard_initial_defaults(self,vals_list,{"state":"open","submitted_id":False,"closed_by":False,"closed_at":False})
        if any(v.get('state','open')!='open' or {'submitted_id','closed_by','closed_at'}.intersection(v) for v in vals_list):
            raise AccessError('لا يمكن إنشاء ملف مغلق أو معتمد مباشرة.')
        rows=super().create(vals_list)
        if any(r.residual<=0 for r in rows):raise ValidationError('البند ليس له رصيد مدين قائم.')
        return rows
    def write(self,vals):
        self.check_access('write');lock(self)
        if {'state','company_id','move_line_id','submitted_id','closed_by','closed_at'}.intersection(vals) or any(r.state not in ('open','disputed') for r in self):
            raise AccessError('ملف المتابعة مقيد؛ استخدم مسار المراجعة المعتمد.')
        return super().write(vals)
    def action_dispute(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='open' or not self.note:raise ValidationError('حدد سبب النزاع في خطة المتابعة أولًا.')
        return super().write({'state':'disputed'})
    def action_submit_close(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state not in ('open','disputed') or not self.currency_id.is_zero(self.residual):
            raise ValidationError('إغلاق الملف لا يسمح به حتى تتم تسوية البند عبر المحاسبة الأصلية.')
        return super().write({'state':'review','submitted_id':self.env.uid})
    def action_validate_close(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='review' or self.submitted_id==self.env.user or self.assigned_id==self.env.user:
            raise AccessError('يلزم مراجع مستقل عن مسؤول المتابعة ومقدم الإغلاق.')
        if not self.currency_id.is_zero(self.residual):raise ValidationError('أعيد فتح الذمة؛ راجع المحاسبة قبل الإغلاق.')
        return super().write({'state':'closed','closed_by':self.env.uid,'closed_at':fields.Datetime.now()})
    def action_reopen(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state not in ('review','closed','disputed'):raise ValidationError('الملف مفتوح بالفعل.')
        if self.state=='closed' and self.residual<=0:raise ValidationError('البند مسوّى؛ لا تعيد فتح ملف بلا تعرض قائم.')
        return super().write({'state':'open','submitted_id':False,'closed_by':False,'closed_at':False})
    def unlink(self):
        raise AccessError('سجل متابعة التحصيل محفوظ ولا يحذف.')

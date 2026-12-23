# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .performance import AREAS,GROUPS,MetricEngine

class ExecutiveDashboard(models.TransientModel):
    _inherit='dmc.trade.kpi.review'
    _rec_name='dashboard_title'
    dashboard_title=fields.Char(compute='_compute_dashboard_summary',string='لوحة الأداء')
    dashboard_subtitle=fields.Char(compute='_compute_dashboard_summary',string='نطاق اللوحة')
    dashboard_total=fields.Integer(compute='_compute_dashboard_summary',string='إجمالي المؤشرات')
    dashboard_targets=fields.Integer(compute='_compute_dashboard_summary',string='أهداف قابلة للتقييم')
    dashboard_without_target=fields.Integer(compute='_compute_dashboard_summary',string='مؤشرات قابلة للقياس بلا هدف')
    dashboard_coverage=fields.Float(compute='_compute_dashboard_summary',string='تغطية البيانات الفعلية %')
    dashboard_calculable_rate=fields.Float(compute='_compute_dashboard_summary',string='قابلية الاحتساب %')
    dashboard_calculable_label=fields.Char(compute='_compute_dashboard_summary',string='قابلية الاحتساب')
    dashboard_zero_sample=fields.Integer(compute='_compute_dashboard_summary',string='مصدر قابل للاحتساب دون سجلات')
    dashboard_populated=fields.Integer(compute='_compute_dashboard_summary',string='مؤشرات لها سجلات فعلية')
    dashboard_target_rate=fields.Float(compute='_compute_dashboard_summary',string='تحقيق المستهدفات %')
    dashboard_target_label=fields.Char(compute='_compute_dashboard_summary',string='تحقيق المستهدفات')
    dashboard_coverage_label=fields.Char(compute='_compute_dashboard_summary',string='تغطية البيانات')
    dashboard_risk_available=fields.Boolean(compute='_compute_risk_summary')
    dashboard_high_risk=fields.Integer(compute='_compute_risk_summary',string='مخاطر متبقية مرتفعة')
    dashboard_overdue_findings=fields.Integer(compute='_compute_risk_summary',string='ملاحظات متأخرة')
    dashboard_open_findings=fields.Integer(compute='_compute_risk_summary',string='ملاحظات مفتوحة')
    @api.depends('area_filter','company_id','calculated_at')
    def _compute_risk_summary(self):
        by_area={'inventory':['INV'],'hr':['HRM'],'sales':['SLS'],'purchase':['PUR'],'logistics':['IMP','PKG','SEA','PRT','GAT'],'transport':['TRN'],'collections':['CRD'],'finance':['FIN','FCM','TRS'],'grc':['GOV','QMS','HSE','ENV','IT','KPI','CMP'],'construction':['CON'],'assets':['AST','WLT'],'manufacturing':['MFG']}
        for r in self:
            r.dashboard_risk_available=False;r.dashboard_high_risk=0;r.dashboard_overdue_findings=0;r.dashboard_open_findings=0
            if not r.calculated_at or r.company_id not in self.env.companies or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_user_manager'):continue
            base=[('company_id','=',r.company_id.id)];rd=base+[('state','=','approved'),('residual_score','>=',15)];fd=base+[('state','!=','done'),('dmc_audit_due_date','!=',False)]
            if r.area_filter:
                codes=by_area[r.area_filter];rd+=[('process_id.code','in',codes)];fd+=[('audit_ids.dmc_process_id.code','in',codes)]
            try:
                r.dashboard_high_risk=self.env['dmc.audit.risk'].search_count(rd)
                r.dashboard_open_findings=self.env['mgmtsystem.nonconformity'].search_count(fd)
                r.dashboard_overdue_findings=self.env['mgmtsystem.nonconformity'].search_count(fd+[('dmc_audit_due_date','<',fields.Date.context_today(r))])
                r.dashboard_risk_available=True
            except AccessError:continue
    @api.depends('area_filter','line_ids.status','line_ids.target_status','line_ids.target_set','line_ids.sample_count')
    def _compute_dashboard_summary(self):
        labels=dict(AREAS)
        for r in self:
            r.dashboard_title='لوحة أداء '+labels[r.area_filter] if r.area_filter else 'لوحة القيادة التنفيذية'
            r.dashboard_subtitle='الفترة المختارة، مؤشرات من المصدر الأصلي أو اعتماد موثق'
            total=len(r.line_ids)
            measured=r.line_ids.filtered(lambda l:l.status in ('measured','verified'))
            populated=measured.filtered(lambda l:l.sample_count>0)
            comparable=populated.filtered(lambda l:l.target_set and l.target_status in ('محقق','دون الهدف'))
            met=len(comparable.filtered(lambda l:l.target_status=='محقق'))
            r.dashboard_total=total
            r.dashboard_targets=len(comparable)
            r.dashboard_without_target=len(measured.filtered(lambda l:not l.target_set))
            r.dashboard_zero_sample=len(measured-populated)
            r.dashboard_populated=len(populated)
            r.dashboard_calculable_rate=100*len(measured)/total if total else 0
            r.dashboard_calculable_label=f'{r.dashboard_calculable_rate:.1f}%' if total else '—'
            r.dashboard_coverage=100*len(populated)/total if total else 0
            r.dashboard_target_rate=100*met/len(comparable) if comparable else 0
            r.dashboard_target_label=f'{r.dashboard_target_rate:.1f}%' if comparable else '—'
            r.dashboard_coverage_label=f'{r.dashboard_coverage:.1f}%' if total else '—'
    def action_calculate(self):
        result=super().action_calculate()
        result['name']=self.dashboard_title
        return result
    def action_open_trend(self):
        self.ensure_one();self.check_access('read')
        if self.company_id not in self.env.companies or not self.env.user.has_group('mgmtsystem.group_mgmtsystem_manager'):
            raise AccessError('تتطلب المقارنة مراجعات إدارية معتمدة وصلاحية القراءة.')
        return {'type':'ir.actions.act_window','name':'مقارنة المؤشرات المعتمدة','res_model':'dmc.grc.kpi.trend','view_mode':'form','target':'new','context':{'default_company_id':self.company_id.id,'default_date_from':self.date_from,'default_date_to':self.date_to}}

class ExecutiveResult(models.TransientModel):
    _inherit='dmc.trade.kpi.result'
    card_status=fields.Selection([('good','محقق'),('attention','دون الهدف'),('observed','قابل للقياس'),('empty','لا سجلات مطابقة'),('unknown','بيانات غير كافية'),('restricted','غير مصرح')],compute='_compute_card_status',string='حالة الأداء')
    @api.depends('status','target_status','sample_count')
    def _compute_card_status(self):
        for r in self:
            r.card_status='restricted' if r.status=='restricted' else 'unknown' if r.status not in ('measured','verified') else 'empty' if r.sample_count==0 else 'good' if r.target_status=='محقق' else 'attention' if r.target_status=='دون الهدف' else 'observed'
    def action_reference(self):
        self.ensure_one();self.check_access('read')
        if self.review_id.company_id not in self.env.companies:raise AccessError('الشركة غير مصرح بها.')
        self.definition_id.check_access('read')
        return {'type':'ir.actions.act_window','name':'تعريف المؤشر ومصدر القياس','res_model':'dmc.trade.kpi.definition','res_id':self.definition_id.id,'view_mode':'form','target':'new'}
    def action_open_source(self):
        self.ensure_one();self.check_access('read');w=self.review_id
        if w.company_id not in self.env.companies or not self.env.user.has_group(GROUPS[self.area]) or self.status=='restricted':
            raise AccessError('صلاحية مدير التطبيق الأصلي والشركة مطلوبة.')
        if self.status=='verified':
            obs=self.env['dmc.trade.kpi.evidence'].search([('definition_id','=',self.definition_id.id),('company_id','=',w.company_id.id),('date_from','=',w.date_from),('date_to','=',w.date_to),('state','=','approved')],limit=1)
            if not obs:return self.action_reference()
            return {'type':'ir.actions.act_window','name':'مصدر القياس المعتمد','res_model':obs._name,'res_id':obs.id,'view_mode':'form','target':'current'}
        e=MetricEngine(w);company=e.company();k=self.code;model=None;domain=[]
        if k in ('COL01','COL02','COL03','COL09','COL06'):
            model='account.move.line';domain=company+[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','>',0),('date','<=',e.today)]
            if k=='COL02':domain += [('date_maturity','<',e.today)]
        elif k in ('COL07','COL08'):
            model='dmc.collection.case';domain=company+[('state','!=','closed')]
            domain += [('next_followup','<',e.today)] if k=='COL07' else [('promise_date','<',e.today),('promise_amount','>',0)]
        elif k=='COL04':
            model='account.payment';domain=company+[('state','=','paid'),('payment_type','=','inbound'),('partner_type','=','customer')]+e.dates('date')
        elif k in ('INV01','INV07'):
            model='stock.quant';domain=company+[('location_id.usage','=','internal')]
            if k=='INV07':domain += [('owner_id','=',False),('quantity','<',0)]
        elif k=='HR01':
            model='hr.employee';domain=company+[('active','=',True)]
        elif k in ('HR02','HR06'):
            e.require('hr_attendance.group_hr_attendance_manager');model='hr.attendance';domain=[('employee_id.company_id','=',w.company_id.id)]
            if k=='HR02':domain += [('check_out','!=',False)]+e.dates('date')
            else:
                from datetime import timedelta
                domain += [('check_out','=',False),('check_in','<',fields.Datetime.now()-timedelta(hours=24))]
        elif k=='HR03':
            e.require('hr_holidays.group_hr_holidays_manager');model='hr.leave';domain=company+[('state','=','validate')]+e.dates('request_date_from')
        elif k=='SAL01':
            model='sale.order';domain=company+[('state','=','sale')]+e.dates('date_order',True)
        elif k=='SAL06':
            model='sale.order.line';domain=company+[('order_id.state','=','sale'),('display_type','=',False),('product_id','!=',False),('product_uom_qty','>',0)]+e.dates('order_id.date_order',True)
        elif k=='SAL02':
            e.require('account.group_account_manager');model='account.move';domain=company+[('state','=','posted'),('move_type','in',['out_invoice','out_refund'])]+e.dates('date')
        elif k in ('INV02','INV03','SAL03','SAL04','PUR03','PUR04','LOG01','LOG02','LOG03'):
            e.require('stock.group_stock_manager')
            model='stock.picking';picking_codes=['internal'] if k.startswith('INV') else ['outgoing'] if k.startswith('SAL') else ['incoming','outgoing'] if k=='LOG03' else ['incoming']
            domain=company+[('picking_type_code','in',picking_codes)]
            domain += [('state','not in',['done','cancel']),('scheduled_date','<',fields.Datetime.now())] if k in ('INV03','SAL04','PUR04') else [('state','=','done')]+e.dates('date_done',True)
        elif k=='PUR01':
            model='purchase.order';domain=company+[('state','=','purchase')]+e.dates('date_approve',True)
        elif k=='PUR02':
            e.require('account.group_account_manager');model='account.move';domain=company+[('state','=','posted'),('move_type','in',['in_invoice','in_refund'])]+e.dates('date')
        elif k=='PUR05':
            e.require('mgmtsystem.group_mgmtsystem_viewer');model='dmc.trade.quality.inspection';domain=company+[('phase','=','receipt'),('purchase_id','!=',False),('state','in',['accepted','rejected'])]+e.dates('reviewed_at',True)
        elif k in ('FIN01','FIN02','FIN03','FIN04','FIN05','FIN06'):
            e.require('account.group_account_manager');model='account.move.line'
            types={'FIN01':['income'],'FIN02':['expense_direct_cost'],'FIN03':['income','expense_direct_cost'],'FIN04':['income','income_other','expense','expense_depreciation','expense_direct_cost'],'FIN05':['asset_cash','asset_receivable','asset_current','asset_prepayments','liability_current','liability_payable','liability_credit_card'],'FIN06':['asset_cash','asset_receivable','asset_current','asset_prepayments','liability_current','liability_payable','liability_credit_card']}[k]
            domain=company+[('parent_state','=','posted'),('account_id.account_type','in',types)]+(e.dates('date') if k in ('FIN01','FIN02','FIN03','FIN04') else [('date','<=',e.today)])
        elif k in ('GRC04','GRC05','GRC13'):
            model='dmc.audit.risk';domain=company+[('state','=','approved')]
            domain += [('review_due','<',e.today)] if k=='GRC05' else [('residual_score','>=',15)]
            if k=='GRC13':domain += [('dmc_risk_category','=','environment')]
        elif k in ('GRC06','GRC08'):
            model='mgmtsystem.nonconformity';domain=company+[('dmc_audit_due_date','!=',False)]
            domain += [('dmc_audit_due_date','<',e.today),('state','!=','done')] if k=='GRC06' else [('state','=','done')]+e.dates('closing_date',True)
        elif k=='GRC02':
            model='mgmtsystem.audit';domain=company+[('dmc_stage','=','issued')]+e.dates('closing_date',True)
        elif k=='GRC09':
            model='dmc.audit.analysis';domain=company+[('analysis_status','=','signals')]+e.dates('run_at',True)
        elif k=='GRC11':
            model='mgmtsystem.review';domain=company+[('dmc_stage','=','issued')]+e.dates('dmc_approved_at',True)
        if not model:return self.action_reference()
        if model not in self.env:return self.action_reference()
        self.env[model].check_access('read')
        return {'type':'ir.actions.act_window','name':'المعاملات الأصلية للمؤشر','res_model':model,'view_mode':'list,form','domain':domain,'target':'current'}

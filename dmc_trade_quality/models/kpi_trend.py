# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from calendar import monthrange
from odoo import fields,models
from odoo.exceptions import AccessError,ValidationError
from .performance import kpi_has_source_access

class KPITrend(models.TransientModel):
    _name='dmc.grc.kpi.trend'
    _description='اتجاه الأداء من المراجعات المعتمدة'
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,string='الشركة / الفرع المحاسبي')
    definition_id=fields.Many2one('dmc.trade.kpi.definition',required=True,string='المؤشر')
    date_from=fields.Date(required=True,default=lambda s:fields.Date.today().replace(month=1,day=1),string='من تاريخ')
    date_to=fields.Date(required=True,default=fields.Date.today,string='إلى تاريخ')
    period_type=fields.Selection([('month','شهر تقويمي كامل'),('year','سنة تقويمية كاملة')],required=True,default='month',string='أساس المقارنة')
    def _eligible(self):
        self.ensure_one()
        if self.company_id not in self.env.companies or not kpi_has_source_access(self.env.user,self.definition_id):
            raise AccessError('صلاحية مدير التطبيق المصدر والشركة مطلوبة.')
        if self.date_from>self.date_to or (self.date_to-self.date_from).days>366*5:
            raise ValidationError('حدد فترة لا تتجاوز خمس سنوات.')
        if self.definition_id.basis=='snapshot':
            raise ValidationError('هذا مؤشر لحظي؛ لا يمثل رصيد نهاية الفترة. راجع اللقطات المعتمدة وفق وقت الاحتساب، ولا تعرضها كمقارنة تاريخية للفترات.')
        m=self.env['dmc.grc.review.kpi'].with_company(self.company_id)
        records=m.search([('company_id','=',self.company_id.id),('definition_id','=',self.definition_id.id),('review_id.dmc_stage','=','issued'),('period_from','>=',self.date_from),('period_to','<=',self.date_to)],order='issued_at desc,id desc')
        # GRC09 scope is narrower in the new dictionary; preserve old snapshots,
        # but never silently compare values calculated with a different definition.
        if self.definition_id.code=='GRC09':
            records=records.filtered(lambda r:r.definition_revision=='2026-12-23-v2')
        seen=set();valid=m.browse()
        for r in records:
            a,b=r.period_from,r.period_to
            complete=(a.day==1 and a.year==b.year and a.month==b.month and b.day==monthrange(b.year,b.month)[1]) if self.period_type=='month' else (a.month==1 and a.day==1 and b.month==12 and b.day==31 and a.year==b.year)
            if complete and (a,b) not in seen:
                seen.add((a,b));valid|=r
        return valid
    def action_compare(self):
        records=self._eligible()
        return {'type':'ir.actions.act_window','name':'اتجاه الأداء المعتمد: '+self.definition_id.name,'res_model':'dmc.grc.review.kpi','view_mode':'list','views':[(self.env.ref('dmc_trade_quality.dmc_kpi_trend_list').id,'list')],'domain':[('id','in',records.ids)],'target':'current'}
    def action_graph(self):
        records=self._eligible().filtered(lambda r:r.numeric_valid and r.sample>0)
        return {'type':'ir.actions.act_window','name':'اتجاه الأداء المعتمد: '+self.definition_id.name,'res_model':'dmc.grc.review.kpi','view_mode':'graph,list,pivot','views':[(self.env.ref('dmc_trade_quality.dmc_kpi_trend_graph').id,'graph'),(self.env.ref('dmc_trade_quality.dmc_kpi_trend_list').id,'list'),(self.env.ref('dmc_trade_quality.dmc_kpi_trend_pivot').id,'pivot')],'domain':[('id','in',records.ids)],'target':'current'}

# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from datetime import datetime,time,timedelta
import pytz
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError

class WarehousePerformance(models.TransientModel):
    _name='dmc.warehouse.performance'
    _description='لوحة الأداء الرقابي للمستودع'
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,string='الشركة / الفرع')
    warehouse_id=fields.Many2one('stock.warehouse',required=True,string='المستودع')
    date_from=fields.Date(required=True,default=lambda s:fields.Date.context_today(s).replace(day=1),string='بداية الفترة')
    date_to=fields.Date(required=True,default=fields.Date.context_today,string='نهاية الفترة')
    received=fields.Integer(readonly=True,string='استلامات مكتملة')
    delivered=fields.Integer(readonly=True,string='تسليمات مكتملة')
    internal=fields.Integer(readonly=True,string='تحويلات داخلية مكتملة')
    receipt_ontime=fields.Char(readonly=True,string='الاستلام في الموعد المخزني')
    delivery_ontime=fields.Char(readonly=True,string='الشحن في الموعد المخزني')
    receipt_hours=fields.Char(readonly=True,string='متوسط زمن الاستلام بالساعات')
    delivery_hours=fields.Char(readonly=True,string='متوسط زمن الصرف بالساعات')
    count_rows=fields.Integer(readonly=True,string='بنود الجرد المطبقة')
    count_matched=fields.Integer(readonly=True,string='بنود الجرد المطبقة المطابقة')
    count_accuracy=fields.Char(readonly=True,string='نسبة مطابقة بنود الجرد المطبقة %')
    overdue=fields.Integer(readonly=True,string='الحركات المفتوحة المتأخرة الآن')
    calculated_at=fields.Datetime(readonly=True,string='وقت الاحتساب')
    timezone=fields.Char(default=lambda s:s.env.context.get('tz') or s.env.user.tz or 'UTC',readonly=True,string='المنطقة الزمنية')
    @api.constrains('company_id','warehouse_id','date_from','date_to')
    def _check(self):
        for w in self:
            if w.company_id not in self.env.companies or w.warehouse_id.company_id!=w.company_id or not self.env.user.has_group('stock.group_stock_manager'):
                raise AccessError('صلاحية مدير المخزون والمستودع المحدد مطلوبة.')
            if w.date_from>w.date_to or (w.date_to-w.date_from).days>366 or w.date_to>fields.Date.context_today(w):
                raise ValidationError('حدد فترة صحيحة لا تتجاوز سنة.')
    def _bounds(self):
        tz=pytz.timezone(self.timezone or 'UTC')
        return (tz.localize(datetime.combine(self.date_from,time.min)).astimezone(pytz.utc).replace(tzinfo=None),tz.localize(datetime.combine(self.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None))
    def _picking_domain(self):
        return [('company_id','=',self.company_id.id),('picking_type_id.warehouse_id','=',self.warehouse_id.id)]
    def _count_domain(self):
        a,b=self._bounds()
        return [('company_id','=',self.company_id.id),('location_id','child_of',self.warehouse_id.view_location_id.id),('applied_at','>=',a),('applied_at','<',b)]
    def action_calculate(self):
        self.ensure_one();self._check()
        a,b=self._bounds()
        sm=self.env['stock.picking'].with_company(self.company_id)
        domain=self._picking_domain()
        rows=sm.search(domain+[('state','=','done'),('date_done','>=',a),('date_done','<',b)],limit=10001)
        if len(rows)>10000:raise ValidationError('المجتمع يتجاوز حد اللوحة؛ قسّم الفترة.')
        inc=rows.filtered(lambda r:r.picking_type_code=='incoming')
        out=rows.filtered(lambda r:r.picking_type_code=='outgoing')
        internal=rows.filtered(lambda r:r.picking_type_code=='internal')
        def ontime(records):
            valid=records.filtered(lambda r:r.date_done and r.scheduled_date)
            return f'{100*len(valid.filtered(lambda r:r.date_done<=r.scheduled_date))/len(valid):.2f}%' if valid else '—'
        def cycle(records):
            valid=records.filtered(lambda r:r.create_date and r.date_done>=r.create_date)
            return f'{sum((r.date_done-r.create_date).total_seconds()/3600 for r in valid)/len(valid):.2f}' if valid else '—'
        counts=self.env['dmc.kpi.inventory.count'].with_company(self.company_id)
        countdom=self._count_domain()
        n=counts.search_count(countdom)
        matched=counts.search_count(countdom+[('matched','=',True)])
        self.write({'received':len(inc),'delivered':len(out),'internal':len(internal),'receipt_ontime':ontime(inc),'delivery_ontime':ontime(out),'receipt_hours':cycle(inc),'delivery_hours':cycle(out),'count_rows':n,'count_matched':matched,'count_accuracy':f'{matched/n*100:.2f}%' if n else '—','overdue':sm.search_count(domain+[('state','not in',['done','cancel']),('scheduled_date','<',fields.Datetime.now())]),'calculated_at':fields.Datetime.now()})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','target':'current'}
    def action_stock_source(self):
        self.ensure_one();self._check();a,b=self._bounds()
        return {'type':'ir.actions.act_window','name':'الحركات المخزنية الأصلية','res_model':'stock.picking','view_mode':'list,form','domain':self._picking_domain()+[('state','=','done'),('date_done','>=',a),('date_done','<',b)],'target':'current'}
    def action_count_source(self):
        self.ensure_one();self._check()
        return {'type':'ir.actions.act_window','name':'أدلة الجرد الأصلية','res_model':'dmc.kpi.inventory.count','view_mode':'list','domain':self._count_domain(),'target':'current'}

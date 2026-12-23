# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from collections import defaultdict
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from odoo.tools.float_utils import float_compare

class InventoryCountEvidence(models.Model):
    _name='dmc.kpi.inventory.count'
    _description='أدلة بنود الجرد الأصلية عند التطبيق'
    _order='applied_at desc,id desc'
    company_id=fields.Many2one('res.company',required=True,index=True,readonly=True)
    source_quant=fields.Integer(required=True,readonly=True,string='معرف سجل الجرد الأصلي')
    product_id=fields.Many2one('product.product',ondelete='restrict',required=True,readonly=True,string='الصنف')
    location_id=fields.Many2one('stock.location',ondelete='restrict',required=True,readonly=True,string='الموقع')
    lot_reference=fields.Char(readonly=True,string='التشغيلة')
    package_reference=fields.Char(readonly=True,string='العبوة الأصلية')
    owner_reference=fields.Char(readonly=True,string='صاحب المخزون')
    unit_id=fields.Many2one('uom.uom',ondelete='restrict',required=True,readonly=True,string='وحدة القياس الأصلية')
    expected=fields.Float(readonly=True,digits='Product Unit',string='الرصيد قبل الجرد')
    counted=fields.Float(readonly=True,digits='Product Unit',string='الكمية المعدودة')
    rounding=fields.Float(readonly=True,string='دقة وحدة القياس')
    matched=fields.Boolean(readonly=True,string='مطابق بالدقة الأصلية')
    applied_at=fields.Datetime(required=True,index=True,readonly=True,string='وقت التطبيق')
    applied_by=fields.Many2one('res.users',required=True,readonly=True,string='مطبق الجرد')
    @api.model_create_multi
    def create(self,vals):raise AccessError('دليل الجرد يؤخذ تلقائيًا من تطبيق الجرد الأصلي فقط.')
    def write(self,vals):raise AccessError('لا يعدل دليل الجرد الأصلي بعد التطبيق.')
    def unlink(self):raise AccessError('دليل الجرد الأصلي محفوظ.')
    @api.model
    def _capture(self,rows):
        # Only invoked by successful native inventory application; no reading with elevated access.
        return super(InventoryCountEvidence,self.sudo()).create(rows)

class StockQuant(models.Model):
    _inherit='stock.quant'
    def _apply_inventory(self,date=None):
        self.check_access('write')
        vals=[]
        for q in self.filtered(lambda r:r.inventory_quantity_set and r.company_id and r.location_id.usage=='internal'):
            rounding=q.product_id.uom_id.rounding
            vals.append(dict(company_id=q.company_id.id,source_quant=q.id,product_id=q.product_id.id,location_id=q.location_id.id,
                lot_reference=q.lot_id.name,package_reference=q.package_id.name,owner_reference=q.owner_id.display_name if q.owner_id else '',
                unit_id=q.product_id.uom_id.id,expected=q.quantity,counted=q.inventory_quantity,rounding=rounding,
                matched=float_compare(q.quantity,q.inventory_quantity,precision_rounding=rounding)==0,applied_at=fields.Datetime.now(),applied_by=self.env.uid))
        result=super()._apply_inventory(date=date)
        if vals:self.env['dmc.kpi.inventory.count']._capture(vals)
        return result

class NativeKPIEvidence(models.Model):
    _inherit='dmc.trade.kpi.evidence'
    operational_native=fields.Boolean(string='احتساب من السجلات التشغيلية الأصلية',default=False)
    operational_timezone=fields.Char(readonly=True,default=lambda s:s.env.context.get('tz') or s.env.user.tz or 'UTC',copy=False,string='المنطقة الزمنية للمصدر')
    native_available=fields.Boolean(compute='_compute_native_available')
    @api.model_create_multi
    def create(self,vals_list):
        for vals in vals_list:
            vals['operational_timezone']=self.env.context.get('tz') or self.env.user.tz or 'UTC'
        return super().create(vals_list)
    def write(self,vals):
        if 'operational_timezone' in vals:
            raise AccessError('المنطقة الزمنية مثبتة عند إنشاء دليل المصدر.')
        return super().write(vals)
    @api.depends('definition_id','operational_native')
    def _compute_definition(self):
        super()._compute_definition()
        for rec in self.filtered(lambda r:r.code=='INV04' and r.operational_native):
            rec.numerator_label='بنود الجرد المطبقة المطابقة بدقة وحدة القياس'
            rec.denominator_label='جميع تطبيقات بنود الجرد، بما فيها إعادة الجرد'
    @api.depends('code')
    def _compute_native_available(self):
        for r in self:r.native_available=r.code in ('INV04','HR04','HR05','PUR06')
    @api.constrains('operational_native','definition_id')
    def _check_native_available(self):
        if any(r.operational_native and not r.native_available for r in self):
            raise ValidationError('مصدر هذا المؤشر لا يدعم الاحتساب الآلي الأصلي حتى الآن.')
    def _operational_inputs(self):
        self.ensure_one();self._authorize()
        if self.code=='INV04':
            from datetime import datetime,time,timedelta
            import pytz
            # Timestamp based on actual application, not a retro-dated stock move.
            tz=pytz.timezone(self.operational_timezone or 'UTC')
            start=tz.localize(datetime.combine(self.date_from,time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            end=tz.localize(datetime.combine(self.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            m=self.env['dmc.kpi.inventory.count'].with_company(self.company_id)
            dom=[('company_id','=',self.company_id.id),('applied_at','>=',start),('applied_at','<',end)]
            n=m.search_count(dom);matches=m.search_count(dom+[('matched','=',True)])
            if not n:raise ValidationError('لم توثق بنود جرد مطبقة في الفترة؛ لا يُعاد بناء جرد تاريخي افتراضيًا.')
            return matches,n,n
        if self.code=='HR04':
            from datetime import datetime,time,timedelta
            import pytz
            if not self.env.user.has_group('hr_attendance.group_hr_attendance_manager'):
                raise AccessError('صلاحية مدير الحضور والانصراف مطلوبة.')
            tz=pytz.timezone(self.operational_timezone or 'UTC')
            today=fields.Datetime.now().replace(tzinfo=pytz.utc).astimezone(tz).date()
            if self.date_to>=today:
                raise ValidationError('انتظر نهاية يوم العمل الأخير قبل احتساب الغياب.')
            start=tz.localize(datetime.combine(self.date_from,time.min)).astimezone(pytz.utc)
            end=tz.localize(datetime.combine(self.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc)
            employee=self.env['hr.employee'].with_company(self.company_id).with_context(active_test=False)
            pop=employee.search([('company_id','=',self.company_id.id)],limit=2001)
            if not pop or len(pop)>2000:raise ValidationError('مجتمع الموارد البشرية غير مكتمل أو يتجاوز حد الفحص.')
            versions=self.env['hr.version'].with_company(self.company_id).with_context(active_test=False).search([('company_id','=',self.company_id.id),('employee_id','in',pop.ids),('contract_date_start','!=',False)],limit=10001)
            if len(versions)>10000 or set(versions.employee_id.ids)!=set(pop.ids):
                raise ValidationError('تواريخ عقود الموظفين غير مكتملة.')
            periods=pop._get_version_periods(start,end,'resource_calendar_id',check_contract=True)
            def merge(ranges):
                result=[]
                for a,b in sorted((a,b) for a,b in ranges if a<b):
                    if result and a<=result[-1][1]:
                        result[-1]=(result[-1][0],max(b,result[-1][1]))
                    else:result.append((a,b))
                return result
            attendance=self.env['hr.attendance'].with_company(self.company_id).search([('employee_id','in',pop.ids),('check_in','<',end.replace(tzinfo=None)),'|',('check_out','=',False),('check_out','>',start.replace(tzinfo=None))],limit=50001)
            if len(attendance)>50000 or any(not a.check_out for a in attendance):
                raise ValidationError('سجلات الحضور المفتوحة أو حجم المجتمع تمنع حساب الغياب بدقة.')
            by_emp=attendance.grouped('employee_id')
            scheduled=covered=0;count=0
            for emp,entries in periods.items():
                expected=[]
                for a,b,cal in entries:
                    if a>=b:continue
                    if not cal or cal.flexible_hours or cal.duration_based or not emp.resource_id:
                        raise ValidationError('جدول عمل مرن أو غير مكتمل؛ يحتاج سياسة حضور معتمدة مستقلة.')
                    work=cal._work_intervals_batch(a,b,resources=emp.resource_id)[emp.resource_id.id]
                    expected.extend((x,y) for x,y,_ in work)
                merged=merge(expected)
                if not merged:continue
                count+=1
                actual=merge([(r.check_in.replace(tzinfo=pytz.utc),r.check_out.replace(tzinfo=pytz.utc)) for r in by_emp.get(emp,attendance.browse())])
                for a,b in merged:
                    scheduled+=(b-a).total_seconds()/3600
                    covered+=sum(max(0,(min(b,y)-max(a,x)).total_seconds())/3600 for x,y in actual if x<b and y>a)
            if scheduled<=0 or not count:raise ValidationError('لا ساعات عمل مجدولة صالحة بعد الإجازات المعتمدة.')
            return max(0,scheduled-covered),scheduled,count
        if self.code=='HR05':
            emp=self.env['hr.employee'].with_company(self.company_id).with_context(active_test=False)
            population=emp.search([('company_id','=',self.company_id.id)],limit=10001)
            if not population or len(population)>10000:raise ValidationError('مجتمع الموظفين غير متاح أو يتجاوز حد التحقق.')
            versions=self.env['hr.version'].with_company(self.company_id).with_context(active_test=False).search([('company_id','=',self.company_id.id),('employee_id','in',population.ids)],limit=30001)
            if len(versions)>30000:raise ValidationError('مجتمع إصدارات العقود يتجاوز حد التحقق.')
            by_employee=defaultdict(list)
            for v in versions:by_employee[v.employee_id.id].append(v)
            start_count=end_count=0;departures=set()
            for employee in population:
                rows=by_employee[employee.id]
                intervals={(v.contract_date_start,v.contract_date_end) for v in rows if v.contract_date_start}
                if not intervals:
                    raise ValidationError('توجد سجلات موظفين دون تواريخ عقود صالحة؛ استكمل التاريخ قبل احتساب الدوران.')
                dates={v.departure_date for v in rows if v.departure_date}
                if not employee.active and not dates and any(start<=self.date_to and (not end or end>=self.date_from) for start,end in intervals):
                    raise ValidationError('توجد حالة مغادرة غير مؤرخة في المجتمع؛ راجع سجلات الموارد البشرية.')
                # Use contract episodes, retaining distinct valid historical departure events.
                for day in dates:
                    if self.date_from<=day<=self.date_to and any(start<=day and (not end or day<=end) for start,end in intervals):
                        departures.add((employee.id,day))
                def employed(day):
                    return any(start<=day and (not end or end>=day) and not any(start<=d<=day and (not end or d<=end) for d in dates) for start,end in intervals)
                start_count+=employed(self.date_from);end_count+=employed(self.date_to)
            avg=(start_count+end_count)/2
            if avg<=0:raise ValidationError('متوسط عدد الموظفين بعقود سارية صفر؛ لا يُحتسب معدل الدوران.')
            return len(departures),avg,len(population)
        if self.code=='PUR06':
            if not self.env.user.has_group('stock.group_stock_user'):
                raise AccessError('صلاحية قراءة المخزون الأصلية مطلوبة.')
            from datetime import datetime,time,timedelta
            import pytz
            tz=pytz.timezone(self.operational_timezone or 'UTC')
            start=tz.localize(datetime.combine(self.date_from,time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            end=tz.localize(datetime.combine(self.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            po=self.env['purchase.order.line'].with_company(self.company_id)
            lines=po.search([('company_id','=',self.company_id.id),('order_id.state','=','purchase'),('display_type','=',False),('date_planned','>=',start),('date_planned','<',end)],limit=5001)
            if len(lines)>5000:raise ValidationError('مجتمع المشتريات يتجاوز 5000 سطر.')
            orders=lines.order_id
            eligible=0;perfect=0
            for order in orders:
                physical=order.order_line.filtered(lambda l:l.product_id and l.product_id.type!='service' and not l.display_type)
                if not physical:continue
                if any(not l.date_planned for l in physical):raise ValidationError('موعد استحقاق بعض بنود الشراء غير مكتمل.')
                if not start<=max(physical.mapped('date_planned'))<end:continue
                eligible+=1
                match=True
                for line in physical:
                    due=line.date_planned
                    receipt_moves=line.move_ids.filtered(lambda m:m.state=='done' and m.picking_id.date_done and m.picking_id.date_done<=due and m.location_id.usage=='supplier' and m.location_dest_id.usage in ('internal','transit'))
                    returned=line.move_ids.filtered(lambda m:m.state=='done' and m.picking_id.date_done and m.picking_id.date_done<=due and m.location_dest_id.usage=='supplier')
                    total=0
                    for move in receipt_moves:
                        for ml in move.move_line_ids.filtered(lambda x:x.quantity>0):
                            total+=ml.product_uom_id._compute_quantity(ml.quantity,line.product_uom_id)
                            inspection=self.env['dmc.trade.quality.inspection'].search([('company_id','=',self.company_id.id),('move_line_id','=',ml.id),('phase','=','receipt'),('state','in',['accepted','rejected']),('reviewed_at','<=',due)],order='reviewed_at desc,id desc',limit=1)
                            if not inspection or inspection.state!='accepted' or not inspection._matches_line(ml):
                                match=False
                            elif line.product_id.product_tmpl_id.dmc_trade_material in ('steel','timber') and not (inspection.packing_list_ref and inspection.certificate_ref):
                                match=False
                    for move in returned:
                        total-=move.product_uom._compute_quantity(move.quantity,line.product_uom_id)
                        match=False
                    if float_compare(total,line.product_qty,precision_rounding=line.product_uom_id.rounding)!=0:match=False
                perfect+=match
            if not eligible:raise ValidationError('لا أوامر شراء مادية مستحقة خلال الفترة.')
            return perfect,eligible,eligible
        raise ValidationError('مصدر تشغيلي غير معرف.')
    def _validated_inputs(self):
        if not self.operational_native:return super()._validated_inputs()
        self.ensure_one()
        # Source document and policy remain independently required.
        if not self.source_reference.strip() or not self.policy_note.strip() or not self.evidence_file:
            raise ValidationError('وثق سياسة القياس ومرجع المصدر وأرفق دليل المراجعة.')
        if len(self.evidence_file)>14*1024*1024:raise ValidationError('حجم الدليل غير صالح.')
        num,den,n=self._operational_inputs()
        return num,den,n,num/den*100
    def action_approve(self):
        if self.operational_native:
            self._ready_review()
            num,den,n,_=self._validated_inputs()
            if n!=self.sample_count or abs(num-self.numerator)>0.00001 or abs(den-self.denominator)>0.00001:
                raise ValidationError('تغير نطاق البيانات الأصلية بعد التقديم؛ أعد المصدر للمراجعة.')
        return super().action_approve()

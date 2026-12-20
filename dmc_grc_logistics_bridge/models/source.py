# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License LGPL-3.0 or later.
from collections import defaultdict
from datetime import datetime,time,timedelta
from math import isfinite
import pytz
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from odoo.tools.float_utils import float_compare

CODES={'LOG04','LOG05','TRA04','TRA05','TRA06','SAL05'}
class TransportTrip(models.Model):
    _inherit='mg.transport.trip'
    dmc_cost_basis=fields.Selection([('weight','الطن'),('volume','المتر المكعب'),('other','أساس آخر موثق')],string='أساس رقابة تكلفة النقل',copy=False)
    dmc_cost_basis_ref=fields.Char(string='مرجع سياسة تخصيص التكلفة',copy=False)
    def write(self,vals):
        if {'dmc_cost_basis','dmc_cost_basis_ref'} & vals.keys() and any(r.state!='draft' for r in self):
            raise AccessError('أساس تكلفة الرحلة يثبت قبل التوزيع.')
        return super().write(vals)
    @api.constrains('dmc_cost_basis','dmc_cost_basis_ref')
    def _check_cost_basis(self):
        if any(r.dmc_cost_basis and not r.dmc_cost_basis_ref for r in self):
            raise ValidationError('وثق مرجع سياسة تخصيص تكلفة الرحلة.')


class ShipmentEvent(models.Model):
    _inherit='mg.shipment.event'
    dmc_gate_exit=fields.Boolean(string='خروج البضاعة من بوابة الميناء')
    dmc_gate_trip_id=fields.Many2one('mg.transport.trip',check_company=True,ondelete='restrict',string='رحلة الخروج الأصلية')
    dmc_gate_proof_id=fields.Many2one('ir.attachment',check_company=True,ondelete='restrict',string='إثبات بوابة الميناء')
    _gate_unique=models.Constraint('UNIQUE(shipment_id,dmc_gate_trip_id)','إثبات الخروج مسجل لهذه الشحنة والرحلة.')
    @api.constrains('dmc_gate_exit','dmc_gate_trip_id','dmc_gate_proof_id','shipment_id','occurred_at','location_id')
    def _check_gate_evidence(self):
        for event in self:
            if not event.dmc_gate_exit:
                if event.dmc_gate_trip_id or event.dmc_gate_proof_id:raise ValidationError('خصص السجل لخروج البضاعة أولًا.')
                continue
            if not self.env.user.has_group('mg_logistics_core.group_logistics_manager') or not self.env.user.has_group('mg_land_transport.group_transport_manager'):
                raise AccessError('تسجيل دليل خروج الميناء لمختصي اللوجستيات والنقل.')
            trip=event.dmc_gate_trip_id;proof=event.dmc_gate_proof_id
            if not trip or not proof or not event.location_id or event.location_id.kind not in ('port','terminal'):
                raise ValidationError('اربط الرحلة والميناء ودليل الخروج الفعلي.')
            proof.check_access('read');trip.check_access('read')
            if proof.public or proof.res_model!='mg.shipment' or proof.res_id!=event.shipment_id.id:
                raise ValidationError('يجب أن يكون إثبات الخروج ملفًا خاصًا مرتبطًا بالشحنة نفسها.')
            if event.shipment_id not in trip.load_ids.order_line_id.order_id.shipment_id or trip.route_id.origin_id!=event.location_id:
                raise ValidationError('الشحنة والرحلة وميناء المغادرة غير متطابقة.')
            if trip.state not in ('in_progress','delivered','closed') or not trip.actual_start or event.occurred_at<trip.actual_start or event.occurred_at>fields.Datetime.now() or (trip.actual_end and event.occurred_at>trip.actual_end):
                raise ValidationError('وقت الخروج يجب أن يقع ضمن تنفيذ الرحلة الأصلي.')

class LogisticsEvidence(models.Model):
    _inherit='dmc.trade.kpi.evidence'
    @api.depends('code')
    def _compute_native_available(self):
        super()._compute_native_available()
        for r in self.filtered(lambda x:x.code in CODES):r.native_available=True
    def _time_bounds(self):
        tz=pytz.timezone(self.operational_timezone or 'Asia/Aden')
        start=tz.localize(datetime.combine(self.date_from,time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        end=tz.localize(datetime.combine(self.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return start,end
    def _operational_inputs(self):
        self.ensure_one()
        if self.code not in CODES:return super()._operational_inputs()
        self._authorize()
        company=self.company_id
        start,end=self._time_bounds()
        dom=[('company_id','=',company.id)]
        def need(group):
            if not self.env.user.has_group(group):raise AccessError('صلاحية التطبيق القطاعي الأصلي مطلوبة.')
        def rows(model,domain):
            r=self.env[model].with_company(company).search(dom+domain,limit=5001)
            if len(r)>5000:raise ValidationError('مجتمع القياس يتجاوز 5000؛ قسّم الفترة.')
            return r
        if self.code=='LOG04':
            need('mg_logistics_core.group_logistics_manager')
            legs=rows('mg.shipment.leg',[('mode','=','sea'),('actual_end','>=',start),('actual_end','<',end)])
            shipments=legs.shipment_id.filtered(lambda x:x.state in ('in_transit','delivered'))
            duration=[]
            for ship in shipments:
                sea=ship.leg_ids.filtered(lambda x:x.mode=='sea')
                if not sea or any(not l.actual_start or not l.actual_end for l in sea):continue
                last=max(sea.mapped('actual_end'))
                if not start<=last<end:continue
                first=min(sea.mapped('actual_start'))
                if last<first:raise ValidationError('تسلسل وقت الشحنة غير صالح.')
                duration.append((last-first).total_seconds()/86400)
            if not duration:raise ValidationError('لا شحنات بحرية مكتملة بمواعيد فعلية في الفترة.')
            return sum(duration),len(duration),len(duration)
        if self.code=='LOG05':
            need('mg_logistics_core.group_logistics_manager');need('mg_land_transport.group_transport_manager')
            events=rows('mg.shipment.event',[('dmc_gate_exit','=',True),('occurred_at','>=',start),('occurred_at','<',end)])
            total=0
            for event in events:
                sea=event.shipment_id.leg_ids.filtered(lambda x:x.mode=='sea')
                if not sea or any(not l.actual_start or not l.actual_end for l in sea):
                    raise ValidationError('توجد حالة خروج دون سجل بحر مكتمل.')
                last=max(sea,key=lambda l:l.actual_end)
                if last.destination_id!=event.location_id or event.occurred_at<last.actual_end:
                    raise ValidationError('وقت وصول الشحنة إلى الميناء لا يتطابق مع دليل الخروج.')
                total+=(event.occurred_at-last.actual_end).total_seconds()/3600
            if not events:raise ValidationError('لا أدلة خروج فعلية مرتبطة بالشحنات خلال الفترة.')
            return total,len(events),len(events)
        if self.code=='TRA04':
            need('equipment_operations_management.group_manager');need('fleet.fleet_group_manager')
            vehicles=rows('fleet.vehicle',[('mg_is_trailer','=',False),('active','=',True)])
            equipment=rows('maintenance.equipment',[('operation_enabled','=',True),('operation_vehicle_id','in',vehicles.ids)])
            if not vehicles or len(equipment)!=len(vehicles):
                raise ValidationError('الربط التشغيلي للمركبات الفعلية غير مكتمل؛ لا تفترض ساعات الإتاحة.')
            limit=(self.date_to-self.date_from).days+1
            capacity=self.env['equipment.operation.capacity'].with_company(company)
            domain=dom+[('equipment_id','in',equipment.ids),('date','>=',self.date_from),('date','<=',self.date_to),('state','=','approved')]
            available,n=capacity._read_group(domain,[],['available_hours:sum','__count'])[0]
            if n!=limit*len(equipment) or not available or available<=0:
                raise ValidationError('يجب اعتماد إتاحة كل مركبة لكل يوم في الفترة.')
            logs=self.env['equipment.operation.log'].with_company(company)
            ldom=dom+[('equipment_id','in',equipment.ids),('date','>=',self.date_from),('date','<=',self.date_to)]
            if logs.search_count(ldom+[('state','!=','approved'),('actual_start','!=',False)]):
                raise ValidationError('توجد سجلات تشغيل فعلية غير معتمدة؛ استكمل الإقفال قبل القياس.')
            productive,count=logs._read_group(ldom+[('state','=','approved')],[],['productive_hours:sum','__count'])[0]
            productive=productive or 0
            if productive>available+0.000001:
                raise ValidationError('ساعات الإنتاج تتجاوز الإتاحة المعتمدة؛ تحقق من التسوية.')
            return productive,available,n
        if self.code in ('TRA05','TRA06'):
            need('mg_land_transport.group_transport_manager');need('account.group_account_manager')
            trips=rows('mg.transport.trip',[('state','=','closed'),('actual_end','>=',start),('actual_end','<',end)])
            if any(not t.dmc_cost_basis or not t.dmc_cost_basis_ref for t in trips):
                raise ValidationError('توجد رحلات مغلقة دون تصنيف معتمد لأساس التكلفة؛ استكمل السياسة قبل الاحتساب.')
            basis='weight' if self.code=='TRA05' else 'volume'
            eligible=trips.filtered(lambda t:t.dmc_cost_basis==basis)
            if not eligible:raise ValidationError('لا رحلات مغلقة على أساس القياس المحدد.')
            amount=0;quantity=0
            ml=self.env['account.move.line'].with_company(company)
            for t in eligible:
                if not t.load_ids or not t.pod_ids:raise ValidationError('رحلة مغلقة دون أدلة تسليم مترابطة.')
                total=0
                for load in t.load_ids:
                    podqty=sum(load.pod_ids.mapped('delivered_quantity'))
                    if float_compare(podqty,load.quantity,precision_digits=6)!=0:
                        raise ValidationError('الكمية المسلمة لا تطابق التخصيص المغلق.')
                    factor=load.order_line_id.unit_weight_kg/1000 if basis=='weight' else load.order_line_id.unit_volume_m3
                    if not isfinite(factor) or factor<=0:raise ValidationError('قياس وزن أو حجم فعلي غير مكتمل.')
                    total+=podqty*factor
                cost,n=ml._read_group(dom+[('parent_state','=','posted'),('mg_trip_id','=',t.id),('date','<=',self.date_to),('account_id.account_type','in',['expense','expense_other','expense_depreciation','expense_direct_cost'])],[],['balance:sum','__count'])[0]
                if not n or cost is None or cost<0:raise ValidationError('لا تكلفة دفترية صالحة ومخصصة للرحلة حتى الإقفال.')
                amount+=cost;quantity+=total
            if quantity<=0:raise ValidationError('الكمية المسلمة غير مكتملة.')
            return amount,quantity,len(eligible)
        if self.code=='SAL05':
            need('sales_team.group_sale_manager');need('mg_land_transport.group_transport_manager')
            orders=rows('sale.order',[('state','=','sale'),('commitment_date','>=',start),('commitment_date','<',end)])
            orders=orders.filtered(lambda o:any(l.product_id and l.product_id.type!='service' and not l.display_type for l in o.order_line))
            if not orders:raise ValidationError('لا أوامر بيع مادية مستحقة خلال الفترة.')
            # Missing commitment dates or pickup proof cannot be reconstructed. Explicitly
            # require all physical orders created through cutoff to have a due date.
            undated=rows('sale.order',[('state','=','sale'),('commitment_date','=',False),('date_order','<',end)])
            if any(any(l.product_id and l.product_id.type!='service' and not l.display_type for l in o.order_line) for o in undated):
                raise ValidationError('توجد أوامر بيع مادية مؤكدة بلا موعد تعهد؛ مجتمع الاستحقاق غير مكتمل.')
            complete=0
            for order in orders:
                transport=order.mg_transport_order_ids
                if not transport:
                    raise ValidationError('توجد مبيعات مستحقة دون أمر نقل أو إثبات استلام أصلي مرتبط؛ لا تفترض قبول العميل.')
                expected=defaultdict(float);actual=defaultdict(float)
                for l in order.order_line.filtered(lambda l:l.product_id and l.product_id.type!='service' and not l.display_type):
                    expected[l.product_id.id]+=l.product_uom_id._compute_quantity(l.product_uom_qty,l.product_id.uom_id)
                for line in transport.line_ids:
                    if not line.product_id or line.product_id.id not in expected:raise ValidationError('ربط أصناف البيع والنقل غير متطابق.')
                    for pod in line.load_ids.pod_ids.filtered(lambda p:p.delivered_at<=order.commitment_date and p.trip_id.state in ('delivered','closed')):
                        if not pod.attachment_ids.filtered(lambda a:not a.public and a.res_model=='mg.transport.pod' and a.res_id==pod.id):continue
                        accepted=pod.delivered_quantity-pod.damaged_quantity
                        actual[line.product_id.id]+=line.uom_id._compute_quantity(accepted,line.product_id.uom_id)
                if all(float_compare(actual[p],q,precision_rounding=self.env['product.product'].browse(p).uom_id.rounding)==0 for p,q in expected.items()):complete+=1
            return complete,len(orders),len(orders)
        raise ValidationError('المصدر غير معرف.')
    def _validated_inputs(self):
        if not self.operational_native or self.code not in CODES:return super()._validated_inputs()
        if not self.source_reference.strip() or not self.policy_note.strip() or not self.evidence_file:
            raise ValidationError('وثق مرجع المصدر ونطاق القياس ودليل المراجعة.')
        num,den,n=self._operational_inputs()
        if not all(isfinite(v) for v in (num,den)) or num<0 or den<=0 or n<=0:
            raise ValidationError('لا توجد مكونات قياس صالحة.')
        return num,den,n,num/den*(100 if self.code in ('SAL05','TRA04') else 1)

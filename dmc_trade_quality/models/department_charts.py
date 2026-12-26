# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
"""Operational charts use disjoint native populations, not metric values.
All reads remain in caller's company and source role. Units are record counts.
"""
from odoo.exceptions import AccessError


def department_visuals(review):
    from .performance import MetricEngine, GROUPS
    review.ensure_one()
    area = review.area_filter
    if not review.env.user.has_group(GROUPS[area]):
        return []
    e = MetricEngine(review)
    c = e.company()
    now, today = e.now, e.today
    result = []

    def chart(title, basis, model, domain, segments, group=None, sector=None, context=None):
        item = {'title': title, 'basis': basis}
        if model not in review.env or (group and (not review.env.ref(group,raise_if_not_found=False)
                or not review.env.user.has_group(group))) or (sector and sector not in review.company_id.dmc_active_sectors()):
            result.append(dict(item, unavailable=True))
            return
        try:
            orm = e.model(model).with_context(**(context or {}))
            total = orm.search_count(domain)
            counts = [dict(label=label, tone=tone, count=orm.search_count(domain + part))
                      for label, tone, part in segments]
            if sum(row['count'] for row in counts) != total:
                result.append(dict(item, unavailable=True))
            else:
                result.append(dict(item, total=total, segments=counts))
        except AccessError:
            result.append(dict(item, unavailable=True))

    def states(title,basis,model,domain,field,partitions,**kw):
        vals = [v for _,_,group in partitions for v in group]
        segments = [(label,tone,[(field,'in',values)]) for label,tone,values in partitions]
        segments.append(('أخرى أو غير محددة','neutral',['|',(field,'=',False),(field,'not in',vals)]))
        chart(title,basis,model,domain,segments,**kw)

    snap = 'لقطة حالية · عدد السجلات لا الكميات أو القيم'
    period = 'الفترة المختارة · عدد السجلات'
    if area == 'hr':
        employees = c+[('active','=',True)]
        chart('اكتمال إسناد الموظفين إلى الإدارات',snap,'hr.employee',employees,
              [('إدارة محددة','green',[('current_version_id.department_id','!=',False)]),
               ('بلا إدارة','red',[('current_version_id.department_id','=',False)])],
              context={'version_id':False})
        chart('اكتمال التصنيف الوظيفي',snap,'hr.employee',employees,
              [('وظيفة محددة','green',[('current_version_id.job_id','!=',False)]),
               ('بلا وظيفة مصنفة','amber',[('current_version_id.job_id','=',False)])],
              context={'version_id':False})
        from .hr_kpi import hr_metric_spec, HR_ATTENDANCE, HR_LEAVE
        contract_model, contract_base, valid, _ = hr_metric_spec(e,'HR07')
        start='current_version_id.contract_date_start'
        end='current_version_id.contract_date_end'
        chart('حالة العقود الحالية المسجلة للموظفين والعمال النشطين',snap,contract_model,contract_base,
              [('سارية','green',valid),('منتهية','red',[(start,'!=',False),(start,'<=',today),(end,'!=',False),(end,'<',today)]),
               ('بداية غير مسجلة أو مستقبلية','amber',['|',(start,'=',False),(start,'>',today)])],context={'version_id':False})
        name,base,manual,_=hr_metric_spec(e,'HR14')
        chart('مصادر تسجيل الحضور المكتمل',period,name,base,
              [('تسجيل دخول أو خروج يدوي','amber',manual),
               ('طرق تسجيل أخرى','teal',[('in_mode','!=','manual'),('out_mode','!=','manual')])],group=HR_ATTENDANCE)
        name,base,pending,_=hr_metric_spec(e,'HR13')
        chart('قرارات الإجازات التي بدأ تاريخها',snap,name,base,
              [('معلقة','amber',pending),('معتمدة','green',[('state','=','validate')]),('مرفوضة','red',[('state','=','refuse')])],group=HR_LEAVE)
    elif area == 'inventory':
        quant = c+[('location_id.usage','=','internal'),('owner_id','=',False)]
        chart('حالة مواضع أرصدة المخزون',snap,'stock.quant',quant,
              [('موجب','green',[('quantity','>',0)]),('صفر','neutral',[('quantity','=',0)]),
               ('سالب','red',[('quantity','<',0)])])
        chart('حالة مواضع المخزون الموجب والمحجوز',snap,'stock.quant',quant+[('quantity','>',0)],
              [('بها حجز','amber',[('reserved_quantity','>',0)]),
               ('دون حجز موجب','teal',[('reserved_quantity','<=',0)])])
    elif area == 'sales':
        states('حالة عروض الأسعار',period,'sale.order',c+e.dates('date_order',True),'state',
              [('مسودة','neutral',['draft']),('مرسلة','teal',['sent']),('مؤكدة','green',['sale']),('ملغاة','red',['cancel'])])
        states('حالة فوترة أوامر البيع المؤكدة',snap,'sale.order',c+[('state','=','sale')],'invoice_status',
              [('جاهزة للفوترة','amber',['to invoice']),('مفوترة','green',['invoiced']),('غير مستحقة','neutral',['no']),('فرصة بيع إضافي','teal',['upselling'])])
    elif area == 'purchase':
        states('سير طلبات وأوامر الشراء',period,'purchase.order',c+e.dates('date_order',True),'state',
              [('عرض','neutral',['draft','sent']),('للاعتماد','amber',['to approve']),('مؤكد','green',['purchase']),('ملغى','red',['cancel'])])
        states('حالة فوترة أوامر الشراء المؤكدة',snap,'purchase.order',c+[('state','=','purchase')],'invoice_status',
              [('بانتظار الفوترة','amber',['to invoice']),('مفوترة','green',['invoiced']),('غير مستحقة','neutral',['no'])])
    elif area == 'logistics':
        open_moves = c+[('state','not in',['done','cancel'])]
        states('حركات الاستلام المفتوحة',snap,'stock.picking',open_moves+[('picking_type_code','=','incoming')],'state',
               [('مسودة','neutral',['draft']),('انتظار','amber',['waiting','confirmed']),('جاهزة','green',['assigned'])])
        states('حركات التسليم المفتوحة',snap,'stock.picking',open_moves+[('picking_type_code','=','outgoing')],'state',
               [('مسودة','neutral',['draft']),('انتظار','amber',['waiting','confirmed']),('جاهزة','green',['assigned'])])
    elif area == 'transport':
        chart('المركبات النشطة وحالة تعيين السائق',snap,'fleet.vehicle',c+[('active','=',True)],
              [('سائق معين','green',[('driver_id','!=',False)]),('بلا سائق مسجل','amber',[('driver_id','=',False)])])
        states('حالة خدمات الأسطول المسجلة',snap,'fleet.vehicle.log.services',c,'state',
              [('جديدة','neutral',['new']),('قيد العمل','amber',['running']),('منجزة','green',['done']),('ملغاة','red',['cancelled','cancel'])])
    elif area in ('collections','finance'):
        account_type = 'asset_receivable' if area=='collections' else 'liability_payable'
        from datetime import timedelta
        residual = '>' if area=='collections' else '<'
        source = c+[('parent_state','=','posted'),('account_id.account_type','=',account_type),
                    ('amount_residual',residual,0),('date','<=',today)]
        chart('أعمار بنود الذمم المفتوحة',snap,'account.move.line',source,
              [('غير مستحقة','green',[('date_maturity','>=',today)]),
               ('1–30 يومًا','teal',[('date_maturity','<',today),('date_maturity','>=',today-timedelta(days=30))]),
               ('31–60 يومًا','amber',[('date_maturity','<',today-timedelta(days=30)),('date_maturity','>=',today-timedelta(days=60))]),
               ('61–90 يومًا','amber',[('date_maturity','<',today-timedelta(days=60)),('date_maturity','>=',today-timedelta(days=90))]),
               ('أكثر من 90 يومًا','red',[('date_maturity','<',today-timedelta(days=90))]),
               ('دون تاريخ استحقاق','neutral',[('date_maturity','=',False)])])
        if area=='collections':
            open_cases=c+[('state','!=','closed')]
            chart('حالة مواعيد ملفات التحصيل المفتوحة',snap,'dmc.collection.case',open_cases,
                [('متأخرة','red',[('next_followup','!=',False),('next_followup','<',today)]),
                 ('مجدولة','green',[('next_followup','>=',today)]),
                 ('غير مجدولة','neutral',[('next_followup','=',False)])])
        else:
            states('حالة القيود خلال الفترة',period,'account.move',c+e.dates('date'),'state',
                   [('مسودة','neutral',['draft']),('مرحلة','green',['posted']),('ملغاة','red',['cancel'])])
    elif area == 'construction':
        g='project.group_project_manager'; sector='construction'; d=c+[('project_id','!=',False)]
        states('حالة مهام المشاريع',snap,'project.task',d,'state',
               [('منجزة','green',['1_done']),('ملغاة','red',['1_canceled']),('مفتوحة','teal',['01_in_progress','02_changes_requested','03_approved','04_waiting_normal','04_waiting_blocked'])],group=g,sector=sector)
        d=d+[('state','not in',['1_done','1_canceled'])]
        chart('استحقاق مهام المشاريع المفتوحة',snap,'project.task',d,
              [('متأخرة','red',[('date_deadline','!=',False),('date_deadline','<',now)]),
               ('مجدولة','green',[('date_deadline','>=',now)]),('بلا موعد','neutral',[('date_deadline','=',False)])],group=g,sector=sector)
    elif area == 'assets':
        g='maintenance.group_equipment_manager'; sector='assets'
        d=c+[('archive','=',False)]
        chart('حالة طلبات الصيانة المسجلة',snap,'maintenance.request',d,
              [('مغلقة','green',[('stage_id.done','=',True)]),('مفتوحة','amber',[('stage_id.done','=',False)])],group=g,sector=sector)
        states('نوع طلبات الصيانة المسجلة',snap,'maintenance.request',d,'maintenance_type',
               [('وقائية','teal',['preventive']),('تصحيحية','amber',['corrective'])],group=g,sector=sector)
    elif area == 'manufacturing':
        g='mrp.group_mrp_manager'; sector='manufacturing'
        states('حالة أوامر التصنيع',snap,'mrp.production',c,'state',
              [('مسودة','neutral',['draft']),('نشطة','teal',['confirmed','progress','to_close']),('منجزة','green',['done']),('ملغاة','red',['cancel'])],group=g,sector=sector)
        chart('استحقاقات أوامر الإنتاج النشطة',snap,'mrp.production',c+[('state','in',['confirmed','progress','to_close'])],
              [('متأخرة','red',[('date_deadline','!=',False),('date_deadline','<',now)]),
               ('مجدولة','green',[('date_deadline','>=',now)]),('بلا موعد','neutral',[('date_deadline','=',False)])],group=g,sector=sector)
    elif area == 'grc':
        states('حالة المخاطر المسجلة',snap,'dmc.audit.risk',c,'state',
              [('مسودة','neutral',['draft']),('معتمدة','teal',['approved']),('مغلقة','green',['closed'])])
        states('حالة المعالجات الرقابية',snap,'dmc.erm.treatment',c,'state',
               [('مسودة','neutral',['draft']),('للمراجعة','amber',['review']),('معتمدة النتيجة','green',['approved'])])
    return result

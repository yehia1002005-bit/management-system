# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from collections import defaultdict
from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.float_utils import float_compare
from .audit import lock, MANAGER, guard_initial_defaults

KINDS=[('credit','العملاء والائتمان والتحصيل'),('inventory','المخزون والأصناف'),
       ('price','الأسعار والخصومات'),('people','الموارد البشرية والرقابة التشغيلية'),
       ('enterprise','المخاطر والبيئة والامتثال')]
GROUPS={'credit':('account.group_account_manager',),'inventory':('stock.group_stock_manager',),
        'price':('sales_team.group_sale_manager','account.group_account_manager'),
        'people':('hr.group_hr_manager','hr_attendance.group_hr_attendance_manager'),
        'enterprise':(MANAGER,)}
MAX_ROWS=10000

def bounded(model,domain):
    rows=model.search(domain,order='id',limit=MAX_ROWS+1)
    if len(rows)>MAX_ROWS:
        raise ValidationError('المجتمع أكبر من 10,000 سجل. حدد نطاقًا أصغر دون إسقاط أي سجل.')
    return rows

class RiskMonitor(models.TransientModel):
    _name='dmc.risk.monitor'
    _description='مركز تحليل المخاطر والمؤشرات الرقابية'
    _rec_name='display_title'
    display_title=fields.Char(compute='_compute_title',string='لوحة الرقابة')
    @api.depends('kind')
    def _compute_title(self):
        for r in self:r.display_title=dict(KINDS).get(r.kind,'مركز الرقابة')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,string='الشركة / الفرع')
    currency_id=fields.Many2one(related='company_id.currency_id')
    kind=fields.Selection(KINDS,required=True,default='credit',string='مجال الرقابة')
    partner_id=fields.Many2one('res.partner',string='عميل محدد')
    category_id=fields.Many2one('product.category',string='فئة الأصناف')
    department_id=fields.Many2one('hr.department',string='الإدارة')
    date_from=fields.Date(required=True,default=lambda s:fields.Date.context_today(s).replace(day=1),string='بداية الفترة')
    date_to=fields.Date(required=True,default=fields.Date.context_today,string='نهاية الفترة')
    stale_days=fields.Integer(default=180,required=True,string='حد عدم الحركة (يوم)')
    discount_limit=fields.Float(default=15,required=True,string='حد الخصم للفحص %')
    calculated_at=fields.Datetime(readonly=True,string='وقت استخراج البيانات')
    population=fields.Integer(readonly=True,string='السجلات المفحوصة')
    signal_count=fields.Integer(readonly=True,string='سجلات تستوجب المراجعة')
    total_amount=fields.Monetary(readonly=True,string='إجمالي التعرض الموجب')
    overdue_amount=fields.Monetary(readonly=True,string='مستحق متأخر')
    credit_amount=fields.Monetary(readonly=True,string='أرصدة دائنة منفصلة')
    overdue_ratio=fields.Char(readonly=True,string='معدل التأخر')
    concentration=fields.Char(readonly=True,string='تركز أكبر عميل')
    note=fields.Text(readonly=True,string='حدود القراءة والمصدر')
    line_ids=fields.One2many('dmc.risk.monitor.line','monitor_id',readonly=True,string='نتائج التحليل')
    def _guard(self):
        self.ensure_one();self.check_access('write')
        if self.company_id not in self.env.companies or not all(self.env.user.has_group(g) for g in GROUPS[self.kind]):
            raise AccessError('صلاحيات مصدر البيانات والشركة المحددة مطلوبة لهذا المجال.')
        if self.date_from>self.date_to or self.date_to>fields.Date.context_today(self) or (self.date_to-self.date_from).days>366:
            raise ValidationError('حدد فترة صحيحة لا تتجاوز سنة.')
        if self.stale_days<1 or not 0<=self.discount_limit<=100:
            raise ValidationError('حدد حدود فحص صالحة.')
        if self.department_id and self.department_id.company_id and self.department_id.company_id!=self.company_id:
            raise ValidationError('الإدارة لا تتبع الشركة المختارة.')
    def _model(self,n):return self.env[n].with_company(self.company_id)
    def _company(self):return [('company_id','=',self.company_id.id)]
    def _line(self,ref,label,**vals):return dict(reference=ref,label=label,**vals)
    def _credit(self):
        now=fields.Date.context_today(self)
        d=self._company()+[('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('date','<=',now),('amount_residual','!=',0)]
        if self.partner_id:d += [('partner_id.commercial_partner_id','=',self.partner_id.commercial_partner_id.id)]
        rows=bounded(self._model('account.move.line'),d)
        grouped=defaultdict(lambda:dict(current=0,days30=0,days60=0,days90=0,days_over90=0,missing_due=0,credits=0,count=0,sales=0,returns=0,invoices=0))
        for r in rows:
            key=r.partner_id.commercial_partner_id.id or 0; x=grouped[key]; x['count']+=1
            if r.amount_residual<0:x['credits']-=r.amount_residual;continue
            if not r.date_maturity:key2='missing_due'
            else:
                days=(now-r.date_maturity).days
                key2='current' if days<=0 else 'days30' if days<=30 else 'days60' if days<=60 else 'days90' if days<=90 else 'days_over90'
            x[key2]+=r.amount_residual
        invoice_dom=self._company()+[('state','=','posted'),('move_type','in',['out_invoice','out_refund']),('date','>=',self.date_from),('date','<=',self.date_to)]
        if self.partner_id:invoice_dom += [('partner_id.commercial_partner_id','=',self.partner_id.commercial_partner_id.id)]
        invs=bounded(self._model('account.move'),invoice_dom)
        for inv in invs:
            key=inv.partner_id.commercial_partner_id.id or 0;x=grouped[key]
            if inv.move_type=='out_invoice':x['sales']+=inv.amount_untaxed_signed;x['invoices']+=1
            else:x['returns']+=abs(inv.amount_untaxed_signed)
        lines=[]
        for pid,x in grouped.items():
            partner=self._model('res.partner').browse(pid)
            gross=sum(x[k] for k in ('current','days30','days60','days90','days_over90','missing_due'))
            overdue=sum(x[k] for k in ('days30','days60','days90','days_over90'))
            flags=[]
            if x['days_over90']:flags.append('تأخر أكثر من 90 يومًا')
            elif overdue:flags.append('ذمم متأخرة')
            if x['missing_due']:flags.append('استحقاق غير محدد')
            if not partner:flags.append('ذمة بلا عميل')
            if x['credits']:flags.append('رصيد دائن غير مسوّى')
            limit=partner.with_company(self.company_id).credit_limit if partner and 'credit_limit' in partner._fields and getattr(self.company_id,'account_use_credit_limit',False) else 0
            if limit>0 and gross>limit:flags.append('التعرض الموجب يتجاوز حد الائتمان المكوّن؛ افحص صافي التعرض والتعاقدات')
            lines.append(self._line(partner.display_name if partner else 'عميل غير محدد','؛ '.join(flags) or 'لا إشارة وفق المعايير المختارة',partner_id=pid or False,source_model='account.move.line',source_id=pid,
                amount=gross,credit_limit=limit,overdue=overdue,credit=x['credits'],sales=x['sales'],returns=x['returns'],invoices=x['invoices'],current=x['current'],days30=x['days30'],days60=x['days60'],days90=x['days90'],days_over90=x['days_over90'],missing_due=x['missing_due'],
                severity='high' if x['days_over90'] or not partner or limit>0 and gross>limit else 'medium' if flags else 'normal',count=x['count']))
        total=sum(x['amount'] for x in lines);due=sum(x['overdue'] for x in lines)
        note='لقطة حالية من أرصدة البنود المرحلة بعملة الشركة؛ التجميع بالعميل التجاري. الأرصدة الدائنة تعرض منفصلة دون مقاصة غير معتمدة. صافي الفواتير المبيعية والإشعارات الدائنة قبل الضريبة حسب تاريخ القيد للفترة المختارة، وليس كل إشعار دائن مرتجعًا ماديًا. شرائح التأخر إشارات للمراجعة وليست تصنيفًا ائتمانيًا أو مخصص خسائر متوقعة.'
        return len(rows)+len(invs),lines,dict(total_amount=total,overdue_amount=due,credit_amount=sum(x['credit'] for x in lines),overdue_ratio=f'{due/total*100:.2f}%' if total else '—',concentration=f'{max((x["amount"] for x in lines),default=0)/total*100:.2f}%' if total else '—',note=note)
    def _inventory(self):
        dom=self._company()+[('location_id.usage','=','internal'),('owner_id','=',False),'|',('quantity','!=',0),('reserved_quantity','!=',0)]
        if self.category_id:dom += [('product_id.categ_id','child_of',self.category_id.id)]
        rows=bounded(self._model('stock.quant'),dom)
        grouped=defaultdict(lambda:dict(qty=0,reserved=0,negative=0,count=0))
        for r in rows:
            x=grouped[r.product_id.id]; x['qty']+=r.quantity;x['reserved']+=r.reserved_quantity;x['count']+=1
            x['negative']+=int(float_compare(r.quantity,0,precision_rounding=r.product_id.uom_id.rounding)<0)
        cutoff=fields.Datetime.now()-timedelta(days=self.stale_days)
        products=self._model('product.product').browse(list(grouped))
        activity=self._model('stock.move')._read_group(self._company()+[('product_id','in',products.ids),('state','=','done'),('date','>=',cutoff)],['product_id'],['__count']) if products else []
        moved={p.id for p,n in activity if n}
        lines=[]
        for p in products:
            x=grouped[p.id];flags=[]
            if x['negative']:flags.append('موقع داخلي بمخزون سالب')
            if float_compare(x['qty'],x['reserved'],precision_rounding=p.uom_id.rounding)<0:flags.append('حجز يتجاوز الرصيد المجمع')
            if x['qty']>0 and p.id not in moved:flags.append('لم تسجل حركة مكتملة خلال نافذة الفحص')
            lines.append(self._line(p.display_name,'؛ '.join(flags) or 'لا إشارة وفق المعايير المختارة',product_id=p.id,source_model='stock.quant',source_id=p.id,qty=x['qty'],reserved=x['reserved'],uom_id=p.uom_id.id,count=x['count'],severity='high' if x['negative'] else 'medium' if flags else 'normal'))
        return len(rows),lines,dict(note='رصيد حالي من مواقع التخزين الداخلية المملوكة فقط؛ لا تجمع وحدات قياس مختلفة ولا تقدّر القيمة الدفترية. عدم الحركة إشارة مبدئية لا يثبت تقادم المخزون أو انخفاض صافي القيمة القابلة للتحقق.')
    def _price(self):
        dom=self._company()+[('order_id.state','=','sale'),('order_id.date_order','>=',fields.Datetime.to_string(self.date_from)),('order_id.date_order','<',fields.Datetime.to_string(self.date_to+timedelta(days=1))),('display_type','=',False),('product_id','!=',False),('product_uom_qty','>',0)]
        if self.category_id:dom += [('product_id.categ_id','child_of',self.category_id.id)]
        if self.partner_id:dom += [('order_id.partner_id.commercial_partner_id','=',self.partner_id.commercial_partner_id.id)]
        rows=bounded(self._model('sale.order.line'),dom);lines=[]
        for r in rows:
            flags=[]
            if r.discount>self.discount_limit:flags.append('خصم يتجاوز حد الفحص')
            if r.price_subtotal<=0:flags.append('قيمة بيع صافية صفرية أو سالبة')
            if flags:
                lines.append(self._line(r.order_id.name+' / '+r.product_id.display_name,'؛ '.join(flags),source_model='sale.order.line',source_id=r.id,product_id=r.product_id.id,partner_id=r.order_id.partner_id.commercial_partner_id.id,discount=r.discount,qty=r.product_uom_qty,amount=r.currency_id._convert(r.price_subtotal,self.currency_id,self.company_id,r.order_id.date_order.date()),uom_id=r.product_uom_id.id,severity='high' if r.price_subtotal<=0 else 'medium',count=1))
        return len(rows),lines,dict(note='أوامر البيع المؤكدة وفق تاريخ UTC، الخصم وقيمة السطر بعد الخصم وقبل الضريبة بعملة الشركة. حد الخصم معيار فحص قابل للتعديل وليس سياسة معتمدة. لا يُحسب ربح تاريخي من تكلفة المنتج الحالية؛ يلزم ربط تكلفة المبيعات المرحلة.')
    def _people_specs(self):
        # Snapshot indicators only; no personal risk scores, no private fields or decisions.
        # Every drill-through is rebuilt server-side with the same company and record domains.
        return [
            ('open_attendance', 'hr.attendance',
             [('employee_id.company_id','=',self.company_id.id),('check_out','=',False)],
             [('check_in','<',fields.Datetime.now()-timedelta(hours=24))],
             'حضور مفتوح أكثر من 24 ساعة؛ تحقق من سجل الوقت ولا تفترض الغياب',
             'employee_id.current_version_id.department_id'),
            ('employee_department', 'hr.employee',
             [('company_id','=',self.company_id.id),('active','=',True)],
             [('current_version_id.department_id','=',False)],
             'موظف نشط بلا إدارة مسجلة؛ راجع الهيكل والتكليف',
             'current_version_id.department_id'),
            ('employee_job', 'hr.employee',
             [('company_id','=',self.company_id.id),('active','=',True)],
             [('current_version_id.job_id','=',False)],
             'موظف نشط بلا وظيفة مصنفة؛ تحقق من الوصف الوظيفي أو المبرر',
             'current_version_id.department_id'),
            ('departure_access', 'hr.employee',
             [('company_id','=',self.company_id.id),('active','=',False),('current_version_id.departure_date','!=',False)],
             [('user_id','!=',False),('user_id.active','=',True)],
             'سجل مغادرة مؤرشف مرتبط بحساب نشط؛ تحقق من التفويض والأدوار الأخرى قبل أي إجراء',
             'current_version_id.department_id'),
        ]

    def _people_domain(self, spec, department=False, signal=False):
        _, _, base, exception, _, dept_field = spec
        domain=list(base)
        if self.department_id:
            domain.append((dept_field,'=',self.department_id.id))
        if signal:
            domain+=exception
            # No department is itself a legitimate aggregation key.
            domain.append((dept_field,'=',department or False))
        return domain

    def _people_model(self, spec):
        return self._model(spec[1]).with_context(active_test=False,version_id=False)

    def _people(self):
        lines=[]; population=0; stats=[]
        for spec in self._people_specs():
            rule,model,_,_,label,dept_field=spec
            # Counts are rule checks (not unique employees); bounded population each time.
            source=self._people_model(spec)
            rows=bounded(source,self._people_domain(spec))
            # Search in the original population under the same user and company.
            signals=bounded(source,self._people_domain(spec)+spec[3]) if rows else source.browse()
            grouped=defaultdict(int)
            for row in signals:
                employee=row.employee_id if model=='hr.attendance' else row
                department=employee.current_version_id.department_id
                grouped[department.id or 0]+=1
            for dept,count in grouped.items():
                d=self._model('hr.department').browse(dept)
                lines.append(self._line(d.display_name if d else 'إدارة غير محددة',label,
                    department_id=dept or False,source_model=model,source_id=dept,
                    people_rule=rule,count=count,severity='medium'))
            population+=len(rows)
            stats.append('%s: %s فحص / %s إشارة'%(label.split('؛')[0],len(rows),len(signals)))
        note=('لقطة حالية من سجلات أودو؛ مجتمع الفحص مجموع مرات فحص السجل عبر القواعد وليس عدد الموظفين الفريد. '
              'إشارات المراجعة مجموعات حسب القاعدة والإدارة؛ راجع المصدر للتحقق، ولا تتخذ قراراً وظيفياً أو عقوبة آلية. '
              'الحساب النشط بعد المغادرة قد يكون مصرحاً لوظيفة أو شركة أخرى. '
              'صفر مجتمع لأي قاعدة يعني عدم وجود مصدر مطابق، وليس نجاح الرقابة. '
              + ' | '.join(stats))
        return population,lines,dict(note=note)
    def _enterprise(self):
        rows=bounded(self._model('dmc.audit.risk'),self._company()+[('state','=','approved')])
        lines=[]
        for r in rows:
            flags=[]
            if r.residual_score>=15:flags.append('خطر متبق مرتفع')
            if r.review_due<fields.Date.context_today(self):flags.append('مراجعة متأخرة')
            if any(c.effectiveness=='not_tested' for c in r.control_ids):flags.append('ضوابط غير مختبرة')
            lines.append(self._line(r.name,'؛ '.join(flags) or 'لا إشارة وفق المعايير المختارة',source_model='dmc.audit.risk',source_id=r.id,score=r.residual_score,count=1,severity='high' if r.residual_score>=15 else 'medium' if flags else 'normal'))
        return len(rows),lines,dict(note='سجل المخاطر المعتمدة فقط؛ تشمل مجالات البيئة والسلامة والامتثال والتشغيل بحسب التقييمات الموثقة. لا تعني نتيجة بلا إشارات خلو المنشأة من المخاطر.')
    @api.model_create_multi
    def create(self, vals_list):
        guard_initial_defaults(self,vals_list,dict.fromkeys({"line_ids","population","signal_count","calculated_at","note","total_amount","overdue_amount","credit_amount","overdue_ratio","concentration"},False))
        if any(set(v)&{'line_ids','population','signal_count','calculated_at','note','total_amount','overdue_amount','credit_amount','overdue_ratio','concentration'} for v in vals_list):
            raise AccessError('نتيجة التحليل تنتج من التنفيذ فقط.')
        return super().create(vals_list)
    def write(self,vals):
        results={'line_ids','population','signal_count','calculated_at','note','total_amount','overdue_amount','credit_amount','overdue_ratio','concentration'}
        if results.intersection(vals):raise AccessError('لا تُعدّل نتائج التحليل يدويًا.')
        if set(vals)&{'company_id','kind','partner_id','category_id','department_id','date_from','date_to','stale_days','discount_limit'}:
            self.line_ids.unlink();vals=dict(vals,calculated_at=False,population=0,signal_count=0,total_amount=0,overdue_amount=0,credit_amount=0,overdue_ratio='—',concentration='—',note=False)
        return super().write(vals)
    def action_calculate(self):
        self._guard()
        n,lines,extra=getattr(self,'_'+self.kind)()
        self.line_ids.unlink()
        super(RiskMonitor,self).write(dict(population=n,signal_count=sum(x['severity']!='normal' for x in lines),calculated_at=fields.Datetime.now(),total_amount=0,overdue_amount=0,credit_amount=0,overdue_ratio='—',concentration='—')|extra)
        if lines:super(RiskMonitorLine,self.env['dmc.risk.monitor.line']).create([dict(x,monitor_id=self.id) for x in lines])
        return {'type':'ir.actions.act_window','name':self.display_title,'res_model':self._name,'res_id':self.id,'view_mode':'form','target':'current'}

class RiskMonitorLine(models.TransientModel):
    _name='dmc.risk.monitor.line'
    _description='إشارة مخاطر قابلة للتحقق'
    _order='severity desc,amount desc,id'
    monitor_id=fields.Many2one('dmc.risk.monitor',required=True,ondelete='cascade')
    company_id=fields.Many2one(related='monitor_id.company_id')
    currency_id=fields.Many2one(related='monitor_id.currency_id')
    reference=fields.Char(readonly=True,string='المرجع / الأصل')
    label=fields.Char(readonly=True,string='نتيجة الفحص')
    severity=fields.Selection([('normal','لا إشارة'),('medium','مراجعة'),('high','أولوية مراجعة')],readonly=True,string='الأولوية')
    partner_id=fields.Many2one('res.partner',readonly=True,string='العميل')
    product_id=fields.Many2one('product.product',readonly=True,string='الصنف')
    department_id=fields.Many2one('hr.department',readonly=True,string='الإدارة')
    amount=fields.Monetary(readonly=True,string='المبلغ')
    overdue=fields.Monetary(readonly=True,string='المتأخر')
    credit=fields.Monetary(readonly=True,string='دائن')
    credit_limit=fields.Monetary(readonly=True,string='حد الائتمان المكوّن')
    sales=fields.Monetary(readonly=True,string='فواتير الفترة قبل الضريبة')
    returns=fields.Monetary(readonly=True,string='إشعارات دائنة للفترة')
    invoices=fields.Integer(readonly=True,string='عدد الفواتير')
    current=fields.Monetary(readonly=True,string='غير مستحق')
    days30=fields.Monetary(readonly=True,string='1–30 يومًا')
    days60=fields.Monetary(readonly=True,string='31–60 يومًا')
    days90=fields.Monetary(readonly=True,string='61–90 يومًا')
    days_over90=fields.Monetary(readonly=True,string='أكثر من 90')
    missing_due=fields.Monetary(readonly=True,string='بلا استحقاق')
    qty=fields.Float(readonly=True,string='الكمية')
    reserved=fields.Float(readonly=True,string='المحجوز')
    uom_id=fields.Many2one('uom.uom',readonly=True,string='الوحدة')
    discount=fields.Float(readonly=True,string='الخصم %')
    score=fields.Integer(readonly=True,string='الخطر المتبقي')
    count=fields.Integer(readonly=True,string='عدد السجلات')
    source_model=fields.Char(readonly=True)
    people_rule=fields.Selection([('open_attendance','حضور مفتوح'),('employee_department','تصنيف الإدارة'),('employee_job','تصنيف الوظيفة'),('departure_access','النفاذ بعد المغادرة')],readonly=True)
    source_id=fields.Integer(readonly=True)
    @api.model_create_multi
    def create(self,vals_list):raise AccessError('الإشارات تنتج من التنفيذ فقط.')
    def write(self,vals):raise AccessError('لا تُعدل إشارات التحليل يدويًا.')
    def action_sales_source(self):
        self.ensure_one();self.check_access('read');w=self.monitor_id;w._guard()
        if w.kind!='credit':raise AccessError('المجال غير مصرح.')
        d=w._company()+[('state','=','posted'),('move_type','in',['out_invoice','out_refund']),('date','>=',w.date_from),('date','<=',w.date_to),('partner_id.commercial_partner_id','=',self.source_id or False)]
        return {'type':'ir.actions.act_window','name':'الفواتير والإشعارات الأصلية','res_model':'account.move','view_mode':'list,form','domain':d,'target':'current'}
    def action_source(self):
        self.ensure_one();self.check_access('read'); w=self.monitor_id;w._guard()
        if w.kind=='people':
            spec=next((x for x in w._people_specs() if x[0]==(self.people_rule or 'open_attendance')),None)
            if not spec or spec[1]!=self.source_model:
                raise AccessError('المصدر لا يطابق قاعدة الموارد البشرية.')
            src=w._people_model(spec);src.check_access('read')
            domain=w._people_domain(spec,department=self.source_id,signal=True)
            return {'type':'ir.actions.act_window','name':'مصدر الإشارة الرقابية الحالية',
                    'res_model':self.source_model,'view_mode':'list,form','domain':domain,
                    'context':{'active_test':False,'version_id':False},'target':'current'}
        if self.source_model not in {'account.move.line','stock.quant','sale.order.line','dmc.audit.risk'}:raise AccessError('المصدر غير صالح.')
        expected={'credit':'account.move.line','inventory':'stock.quant','price':'sale.order.line','people':'hr.attendance','enterprise':'dmc.audit.risk'}
        if expected[w.kind]!=self.source_model:raise AccessError('المصدر لا يطابق صلاحية المجال.')
        src=w._model(self.source_model);src.check_access('read')
        d=w._company()
        if w.kind=='credit':
            d += [('parent_state','=','posted'),('account_id.account_type','=','asset_receivable'),('amount_residual','!=',0),('partner_id.commercial_partner_id','=',self.source_id or False)]
        elif w.kind=='inventory':
            d += [('location_id.usage','=','internal'),('product_id','=',self.source_id),('owner_id','=',False)]
        else:d += [('id','=',self.source_id)]
        return {'type':'ir.actions.act_window','name':'مصدر الإشارة الرقابية','res_model':self.source_model,'view_mode':'list,form','domain':d,'target':'current'}

class CorporateRisk(models.Model):
    _inherit='dmc.audit.risk'
    dmc_risk_category=fields.Selection([('credit','ائتماني'),('market','سوقي وتسعير'),('liquidity','سيولة وتحصيل'),('inventory','مخزون وأصول'),('people','موارد بشرية'),('environment','بيئي واستدامة'),('safety','صحة وسلامة'),('compliance','امتثال وقانوني'),('technology','تقني وأمن معلومات'),('operations','تشغيلي'),('strategic','استراتيجي'),('other','أخرى')],default='other',required=True,string='فئة الخطر')
    dmc_risk_partner_id=fields.Many2one('res.partner',string='العميل / الطرف المعني')
    dmc_risk_product_id=fields.Many2one('product.product',string='الصنف المعني')
    dmc_risk_department_id=fields.Many2one('hr.department',string='الإدارة المعنية')
    dmc_risk_evidence=fields.Char(string='مرجع دليل التقييم ومصدر البيانات')
    dmc_risk_indicator=fields.Char(string='مؤشر المخاطر وحد الاستجابة')
    dmc_environment_aspect=fields.Text(string='الجانب البيئي والأثر')
    dmc_environment_obligation=fields.Text(string='الالتزام التنظيمي أو التعاقدي')
    @api.constrains('company_id','dmc_risk_department_id','dmc_risk_partner_id','dmc_risk_product_id')
    def _check_subject_company(self):
        for r in self:
            for entity in (r.dmc_risk_department_id,r.dmc_risk_partner_id,r.dmc_risk_product_id):
                if entity and entity.company_id and entity.company_id!=r.company_id:raise ValidationError('الطرف أو الأصل المحدد يتبع شركة أخرى.')
    def action_approve(self):
        for r in self:
            if r.dmc_risk_category!='other' and (not r.dmc_risk_evidence or not r.dmc_risk_indicator):
                raise ValidationError('حدد مصدر تقييم الخطر ومؤشرًا وحد استجابة موثقين.')
            if r.dmc_risk_category=='environment' and not (r.dmc_environment_aspect and r.dmc_environment_obligation):
                raise ValidationError('وثّق الجانب البيئي والأثر والالتزام المطبق.')
        return super().action_approve()

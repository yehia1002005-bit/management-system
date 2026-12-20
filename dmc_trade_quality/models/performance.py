# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from datetime import datetime,time,timedelta
import pytz
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError

AREAS=[("inventory","المخزون"),("hr","الموارد البشرية"),("sales","المبيعات"),("purchase","المشتريات"),("logistics","اللوجستيات"),("transport","النقل والأسطول"),("collections","التحصيل والمتابعة"),("finance","المؤشرات المالية")]
GROUPS=dict(inventory="stock.group_stock_manager",hr="hr.group_hr_manager",sales="sales_team.group_sale_manager",purchase="purchase.group_purchase_manager",logistics="stock.group_stock_manager",transport="fleet.fleet_group_manager",collections="account.group_account_manager",finance="account.group_account_manager")
UNITS=[("count","عدد"),("pct","%"),("hour","ساعة"),("day","يوم"),("money","عملة الشركة"),("ratio","مرة"),("money_ton","عملة الشركة/طن"),("money_m3","عملة الشركة/م³")]

class KPIDefinition(models.Model):
    _name="dmc.trade.kpi.definition"
    _description="قاموس مؤشرات الأداء"
    _order="area,code"
    code=fields.Char(required=True,index=True,string="الرمز")
    name=fields.Char(required=True,string="المؤشر")
    area=fields.Selection(AREAS,required=True,string="المجال")
    unit=fields.Selection(UNITS,required=True,string="الوحدة")
    basis=fields.Selection([("period","الفترة"),("snapshot","وقت الاحتساب"),("blocked","يتطلب بيانات إضافية"),("verified","فترة موثقة ومعتمدة")],required=True,string="الأساس")
    direction=fields.Selection([("high","الأعلى أفضل"),("low","الأقل أفضل"),("neutral","للمتابعة")],required=True,default="neutral",string="اتجاه الأداء")
    formula=fields.Text(required=True,string="طريقة الاحتساب")
    source=fields.Text(required=True,string="مصدر البيانات")
    reference=fields.Char(string="مرجع المنهجية")
    limitation=fields.Text(string="قيد التفسير / متطلب البيانات")
    _unique_code=models.Constraint("UNIQUE(code)","رمز المؤشر يجب أن يكون فريدًا.")

class KPITarget(models.Model):
    _name="dmc.trade.kpi.target"
    _description="أهداف مؤشرات الأداء"
    company_id=fields.Many2one("res.company",required=True,default=lambda s:s.env.company,index=True,string="الشركة")
    definition_id=fields.Many2one("dmc.trade.kpi.definition",required=True,ondelete="restrict",index=True,string="المؤشر")
    date_from=fields.Date(required=True,string="من تاريخ")
    date_to=fields.Date(required=True,string="إلى تاريخ")
    value=fields.Float(required=True,digits=(16,4),string="الهدف")
    reason=fields.Text(required=True,string="مبرر الهدف / مرجع الاعتماد")
    _unique_target=models.Constraint("UNIQUE(company_id,definition_id,date_from,date_to)","الهدف موجود لنفس الشركة والفترة.")
    @api.constrains("date_from","date_to","definition_id","value")
    def _check_target(self):
        for r in self:
            if r.date_to<r.date_from or r.definition_id.basis=="blocked":
                raise ValidationError("الفترة أو مصدر المؤشر غير صالح.")
            if r.definition_id.unit=="pct" and (r.value<0 or (r.definition_id.code!="HR05" and r.value>100)):
                raise ValidationError("النسبة بين 0 و100.")

class KPIReview(models.TransientModel):
    _name="dmc.trade.kpi.review"
    _description="لوحة الأداء التنفيذية"
    company_id=fields.Many2one("res.company",required=True,default=lambda s:s.env.company,string="الشركة")
    currency_id=fields.Many2one(related="company_id.currency_id",string="عملة الشركة")
    date_from=fields.Date(required=True,default=lambda s:fields.Date.context_today(s).replace(day=1),string="من تاريخ")
    date_to=fields.Date(required=True,default=fields.Date.context_today,string="إلى تاريخ")
    timezone=fields.Char(readonly=True,default=lambda s:s.env.user.tz or "Asia/Aden",string="المنطقة الزمنية")
    calculated_at=fields.Datetime(readonly=True,string="وقت الاحتساب")
    line_ids=fields.One2many("dmc.trade.kpi.result","review_id",readonly=True,string="نتائج الأداء")
    @api.constrains("company_id","date_from","date_to")
    def _check_period(self):
        for r in self:
            if r.company_id not in self.env.companies:raise AccessError("الشركة غير مصرح بها.")
            if r.date_to<r.date_from or (r.date_to-r.date_from).days>366:raise ValidationError("اختر فترة صحيحة لا تتجاوز سنة.")
    def action_calculate(self):
        self.ensure_one();self._check_period()
        targets={t.definition_id.id:t for t in self.env["dmc.trade.kpi.target"].search([("company_id","=",self.company_id.id),("date_from","=",self.date_from),("date_to","=",self.date_to)])}
        engine=MetricEngine(self);vals=[]
        for d in self.env["dmc.trade.kpi.definition"].search([]):
            status="no_data";v=0.0;n=0;detail=d.limitation or ""
            if not self.env.user.has_group(GROUPS[d.area]):status="restricted";detail="صلاحية مدير التطبيق المصدر مطلوبة."
            elif d.basis=="blocked":status="blocked"
            elif d.basis=="verified":
                from .kpi_evidence import FINANCE_CODES
                if d.code in FINANCE_CODES and not self.env.user.has_group("account.group_account_manager"):
                    status="restricted";detail="صلاحية مدير المحاسبة مطلوبة."
                else:
                    observation=self.env["dmc.trade.kpi.evidence"].search([("definition_id","=",d.id),("company_id","=",self.company_id.id),("date_from","=",self.date_from),("date_to","=",self.date_to),("state","=","approved")],limit=1)
                    if observation:
                        v,n,status=observation.result,observation.sample_count,"verified"
                        detail="مصدر معتمد: "+observation.source_reference+"؛ "+(d.limitation or "")
                    else:
                        status="blocked";detail="لا يوجد مصدر معتمد لنفس الشركة والفترة. "+(d.limitation or "")
            else:
                try:
                    result=engine.compute(d.code)
                    if result is not None:v,n=result;status="measured"
                except AccessError:status="restricted";detail="السجلات المصدرية غير متاحة للصلاحية الحالية."
            t=targets.get(d.id) if status!="restricted" else False;has=bool(t and status in ("measured","verified"))
            vals.append(fields.Command.create({"definition_id":d.id,"status":status,"value":v,"sample_count":n,"detail":detail,"target_set":bool(t),"target":t.value if t else 0.0,"variance":v-t.value if has else 0.0,"target_status":("متابعة" if d.direction=="neutral" else "محقق" if (v>=t.value if d.direction=="high" else v<=t.value) else "دون الهدف") if has else "غير محدد"}))
        self.line_ids.unlink();self.write({"calculated_at":fields.Datetime.now(),"line_ids":vals})
        return {"type":"ir.actions.act_window","name":"لوحة الأداء التنفيذية","res_model":self._name,"res_id":self.id,"view_mode":"form","target":"current"}

class KPIResult(models.TransientModel):
    _name="dmc.trade.kpi.result"
    _description="قراءة مؤشر الأداء"
    _order="area,code"
    review_id=fields.Many2one("dmc.trade.kpi.review",required=True,ondelete="cascade")
    definition_id=fields.Many2one("dmc.trade.kpi.definition",required=True,readonly=True)
    code=fields.Char(related="definition_id.code",store=True,string="الرمز")
    area=fields.Selection(related="definition_id.area",store=True,string="المجال")
    name=fields.Char(related="definition_id.name",string="المؤشر")
    unit=fields.Selection(related="definition_id.unit",string="الوحدة")
    formula=fields.Text(related="definition_id.formula",string="المعادلة")
    source=fields.Text(related="definition_id.source",string="المصدر")
    basis=fields.Selection(related="definition_id.basis",string="الأساس")
    status=fields.Selection([("measured","محتسب"),("verified","مصدر معتمد"),("no_data","لا بيانات كافية"),("blocked","مصدر غير مكتمل"),("restricted","صلاحية غير كافية")],readonly=True,string="حالة البيانات")
    value=fields.Float(readonly=True,digits=(16,4),string="القيمة")
    target_set=fields.Boolean(readonly=True,string="هدف معتمد")
    target=fields.Float(readonly=True,digits=(16,4),string="الهدف")
    variance=fields.Float(readonly=True,digits=(16,4),string="الانحراف")
    sample_count=fields.Integer(readonly=True,string="عدد السجلات")
    detail=fields.Text(readonly=True,string="ملاحظة")
    value_display=fields.Char(compute="_compute_labels",string="النتيجة")
    target_display=fields.Char(compute="_compute_labels",string="الهدف")
    variance_display=fields.Char(compute="_compute_labels",string="الانحراف")
    target_status=fields.Char(readonly=True,string="تحقيق الهدف")
    @api.depends("status","value","target_set","target","variance")
    def _compute_labels(self):
        for r in self:
            r.value_display=f"{r.value:,.2f}" if r.status in ("measured","verified") else "—"
            r.target_display=f"{r.target:,.2f}" if r.target_set else "—"
            r.variance_display=f"{r.variance:+,.2f}" if r.target_set and r.status in ("measured","verified") else "—"

class MetricEngine:
    """Company-scoped native ORM; no sudo, no arbitrary SQL."""
    def __init__(self,r):
        self.r=r;self.env=r.env;self.c=r.company_id.id;self.cache={}
        tz=pytz.timezone(r.timezone or "Asia/Aden")
        self.start=tz.localize(datetime.combine(r.date_from,time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        self.end=tz.localize(datetime.combine(r.date_to+timedelta(days=1),time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        self.today=datetime.now(tz).date()
    def model(self,n):return self.env[n].with_company(self.r.company_id)
    def dates(self,f,dt=False):return [(f,">=",self.start if dt else self.r.date_from),(f,"<",self.end) if dt else (f,"<=",self.r.date_to)]
    def company(self):return [("company_id","=",self.c)]
    def count(self,n,d):
        x=self.model(n).search_count(d);return x,x
    def total(self,n,d,f):
        val,num=self.model(n)._read_group(d,[],[f+":sum","__count"])[0]
        return val or 0.0,num
    def require(self,g):
        if not self.env.user.has_group(g):raise AccessError("source")
    def picks(self,code,done=True):
        key=(code,done)
        if key not in self.cache:
            d=self.company()+[("picking_type_code","=",code)]
            if done:d += [("state","=","done")]+self.dates("date_done",True)
            else:d += [("state","not in",["done","cancel"]),("scheduled_date","<",fields.Datetime.now())]
            self.cache[key]=self.model("stock.picking").search_fetch(d,["date_done","scheduled_date","create_date","backorder_id"])
        return self.cache[key]
    def ontime(self,code):
        rows=self.picks(code).filtered(lambda x:x.scheduled_date and x.date_done)
        return (100*sum(x.date_done<=x.scheduled_date for x in rows)/len(rows),len(rows)) if rows else None
    def ledger(self,types,period=True):
        d=self.company()+[("parent_state","=","posted"),("account_id.account_type","in",types)]
        d+=self.dates("date") if period else [("date","<=",self.today)]
        return self.total("account.move.line",d,"balance")
    def invoices(self,types):
        return self.total("account.move",self.company()+[("state","=","posted"),("move_type","in",types)]+self.dates("date"),"amount_untaxed_signed")
    def receivables(self,overdue=False):
        d=self.company()+[("parent_state","=","posted"),("account_id.account_type","=","asset_receivable"),("amount_residual",">",0),("date","<=",self.today)]
        if overdue:d+=[("date_maturity","<",self.today)]
        return self.total("account.move.line",d,"amount_residual")
    def compute(self,k):
        if k=="INV01":
            rows=self.model("stock.quant")._read_group(self.company()+[("location_id.usage","=","internal")],["product_id"],["quantity:sum"])
            return sum(bool(p) and qty>0 for p,qty in rows),len(rows)
        if k in ("INV02","INV03"):
            n=len(self.picks("internal",k=="INV02"));return n,n
        if k=="HR01":return self.count("hr.employee",self.company()+[("active","=",True)])
        if k=="HR02":
            self.require("hr_attendance.group_hr_attendance_manager")
            return self.total("hr.attendance",[("employee_id.company_id","=",self.c),("check_out","!=",False)]+self.dates("date"),"worked_hours")
        if k=="HR03":
            self.require("hr_holidays.group_hr_holidays_manager")
            return self.count("hr.leave",self.company()+[("state","=","validate")]+self.dates("request_date_from"))
        if k=="SAL01":return self.count("sale.order",self.company()+[("state","=","sale")]+self.dates("date_order",True))
        if k=="SAL02":
            self.require("account.group_account_manager");return self.invoices(["out_invoice","out_refund"])
        if k=="SAL03":
            self.require("stock.group_stock_manager");return self.ontime("outgoing")
        if k=="SAL04":
            self.require("stock.group_stock_manager");n=len(self.picks("outgoing",False));return n,n
        if k=="PUR01":return self.count("purchase.order",self.company()+[("state","=","purchase")]+self.dates("date_approve",True))
        if k=="PUR02":
            self.require("account.group_account_manager");a,n=self.invoices(["in_invoice","in_refund"]);return -a,n
        if k=="PUR03":
            self.require("stock.group_stock_manager");return self.ontime("incoming")
        if k=="PUR04":
            self.require("stock.group_stock_manager");n=len(self.picks("incoming",False));return n,n
        if k=="PUR05":
            self.require("mgmtsystem.group_mgmtsystem_viewer")
            d=self.company()+[("phase","=","receipt"),("purchase_id","!=",False),("state","in",["accepted","rejected"])]+self.dates("reviewed_at",True)
            _,n=self.count("dmc.trade.quality.inspection",d)
            return (100*self.count("dmc.trade.quality.inspection",d+[("state","=","accepted")])[0]/n,n) if n else None
        if k=="LOG01":
            n=len(self.picks("incoming"));return n,n
        if k=="LOG02":
            r=self.picks("incoming").filtered(lambda x:x.date_done and x.create_date and x.date_done>=x.create_date)
            return (sum((x.date_done-x.create_date).total_seconds()/3600 for x in r)/len(r),len(r)) if r else None
        if k=="LOG03":
            r=self.picks("incoming")+self.picks("outgoing")
            return (100*sum(bool(x.backorder_id) for x in r)/len(r),len(r)) if r else None
        if k=="TRA01":return self.count("fleet.vehicle",self.company()+[("active","=",True)])
        if k=="TRA02":return self.total("fleet.vehicle.log.services",self.company()+[("state","=","done")]+self.dates("date"),"amount")
        if k=="TRA03":return self.count("fleet.vehicle.log.services",self.company()+[("state","=","done")]+self.dates("date"))
        if k=="COL01":return self.receivables()
        if k=="COL02":return self.receivables(True)
        if k=="COL03":
            v,n=self.receivables();over,_=self.receivables(True);return (100*over/v,n) if v>0 else None
        if k=="COL04":return self.total("account.payment",self.company()+[("state","=","paid"),("payment_type","=","inbound"),("partner_type","=","customer")]+self.dates("date"),"amount_company_currency_signed")
        if k=="FIN01":
            a,n=self.ledger(["income"]);return (-a,n) if n else None
        if k=="FIN02":
            a,n=self.ledger(["expense_direct_cost"]);return (a,n) if n else None
        if k=="FIN03":
            a,n=self.ledger(["income"]);b,m=self.ledger(["expense_direct_cost"]);return (100*(-a-b)/(-a),n+m) if a<0 and m else None
        if k=="FIN04":
            a,n=self.ledger(["income","income_other","expense","expense_depreciation","expense_direct_cost"]);return (-a,n) if n else None
        if k in ("FIN05","FIN06"):
            a,n=self.ledger(["asset_cash","asset_receivable","asset_current","asset_prepayments"],False)
            b,m=self.ledger(["liability_current","liability_payable","liability_credit_card"],False)
            if not n+m:return None
            if k=="FIN06":return a+b,n+m
            return (a/(-b),n+m) if b<0 else None
        raise ValidationError("رمز مؤشر غير معرّف.")

# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare

MATERIAL = [("steel", "حديد"), ("timber", "أخشاب"), ("both", "مشترك")]
PHASE = [
    ("supplier", "تقييم المورد"), ("pre_shipping", "قبل الشحن"),
    ("port", "الميناء والتفريغ"), ("transport", "النقل والبوابة"),
    ("receipt", "الاستلام المخزني"), ("storage", "التخزين والجرد"),
    ("outbound", "الصرف والتحميل"), ("customer", "التسليم وشكوى العميل"),
]
APPROVER = "mgmtsystem.group_mgmtsystem_user_manager"


class ProductTemplate(models.Model):
    _inherit = "product.template"

    dmc_trade_material = fields.Selection(MATERIAL[:2], string="قطاع المادة")


class TradeQualityTemplate(models.Model):
    _name = "dmc.trade.quality.template"
    _description = "قالب فحص الجودة لتجارة الحديد والأخشاب"
    _order = "phase, material, name"

    name = fields.Char(string="القالب", required=True, translate=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="الشركة", index=True)
    material = fields.Selection(MATERIAL, string="قطاع المادة", required=True, default="both")
    phase = fields.Selection(PHASE, required=True, string="المرحلة")
    line_ids = fields.One2many("dmc.trade.quality.template.line", "template_id", string="بنود التحقق")


class TradeQualityTemplateLine(models.Model):
    _name = "dmc.trade.quality.template.line"
    _description = "بند قالب فحص"
    _order = "sequence,id"

    template_id = fields.Many2one("dmc.trade.quality.template", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="template_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="معيار التحقق", required=True, translate=True)
    mandatory = fields.Boolean(string="إلزامي", default=True)


class TradeQualityInspection(models.Model):
    _name = "dmc.trade.quality.inspection"
    _description = "فحص جودة الحديد والأخشاب"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "inspection_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(string="رقم الفحص", required=True, default="NEW", readonly=True, copy=False, index=True, tracking=True)
    company_id = fields.Many2one("res.company", string="الشركة", required=True, default=lambda s: s.env.company, index=True)
    inspection_date = fields.Datetime(string="تاريخ الفحص", required=True, default=fields.Datetime.now, index=True)
    material = fields.Selection(MATERIAL, string="قطاع المادة", required=True, default="both", index=True)
    phase = fields.Selection(PHASE, string="المرحلة", required=True, index=True)
    partner_id = fields.Many2one("res.partner", string="المورد / العميل / الطرف المعني", required=True, index=True, check_company=True)
    purchase_id = fields.Many2one("purchase.order", string="أمر الشراء", check_company=True, index=True)
    sale_id = fields.Many2one("sale.order", string="أمر البيع", check_company=True, index=True)
    picking_id = fields.Many2one("stock.picking", string="الحركة المخزنية", check_company=True, index=True, ondelete="restrict")
    move_line_id = fields.Many2one("stock.move.line", string="سطر الاستلام أو التسليم", check_company=True, index=True, ondelete="set null")
    product_id = fields.Many2one("product.product", string="الصنف", check_company=True, index=True)
    supplier_bundle_ref = fields.Char(string="معرّف بندل المورد / العبوة")
    certificate_ref = fields.Char(string="مرجع شهادة الجودة أو المواصفات")
    packing_list_ref = fields.Char(string="مرجع قائمة التعبئة")
    shipment_ref = fields.Char(string="مرجع الشحنة / بوليصة الشحن")
    actual_pieces = fields.Integer(string="عدد القطع الفعلي")
    actual_net_kg = fields.Float(string="الوزن الصافي الفعلي (كجم)", digits=(16, 3))
    actual_volume_m3 = fields.Float(string="الحجم الفعلي (م³)", digits=(16, 4))
    moisture_percent = fields.Float(string="رطوبة الأخشاب (%)", digits=(5, 2))
    measurement_notes = fields.Text(string="المواصفات والقياسات والأدلة")
    rejection_reason = fields.Text(string="سبب الرفض")
    review_notes = fields.Text(string="ملاحظات المراجعة")
    template_id = fields.Many2one("dmc.trade.quality.template", string="قالب الفحص", check_company=True)
    line_ids = fields.One2many("dmc.trade.quality.line", "inspection_id", string="نتائج الفحص", copy=False)
    state = fields.Selection([("draft","مسودة"),("review","بانتظار الاعتماد"),("accepted","مقبول"),("rejected","مرفوض")], string="الحالة", default="draft", required=True, tracking=True, index=True, copy=False)
    submitted_by = fields.Many2one("res.users", string="الفاحص", readonly=True, copy=False, tracking=True)
    submitted_at = fields.Datetime(string="وقت تقديم الفحص", readonly=True, copy=False)
    reviewed_by = fields.Many2one("res.users", string="المعتمِد", readonly=True, copy=False, tracking=True)
    reviewed_at = fields.Datetime(string="وقت القرار", readonly=True, copy=False)
    nonconformity_id = fields.Many2one("mgmtsystem.nonconformity", string="حالة عدم المطابقة", readonly=True, copy=False, check_company=True, ondelete="restrict")
    line_quantity = fields.Float(string="كمية الحركة وقت الفحص", readonly=True, copy=False, digits="Product Unit")
    line_uom_id = fields.Many2one("uom.uom", string="وحدة الحركة وقت الفحص", readonly=True, copy=False)
    line_lot_id = fields.Many2one("stock.lot", string="التشغيلة وقت الفحص", readonly=True, copy=False, check_company=True)
    line_source_package_id = fields.Many2one("stock.package", string="عبوة المصدر وقت الفحص", readonly=True, copy=False)
    line_dest_package_id = fields.Many2one("stock.package", string="عبوة الوجهة وقت الفحص", readonly=True, copy=False)

    acceptance_score = fields.Float(string="نسبة القبول (%)", compute="_compute_performance", store=True, aggregator="avg")
    review_hours = fields.Float(string="متوسط زمن المراجعة (ساعة)", compute="_compute_performance", store=True, aggregator="avg")

    @api.depends("state","submitted_at","reviewed_at")
    def _compute_performance(self):
        for rec in self:
            rec.acceptance_score = 100.0 if rec.state == "accepted" else 0.0
            rec.review_hours = max(0.0,(rec.reviewed_at-rec.submitted_at).total_seconds()/3600) if rec.submitted_at and rec.reviewed_at else 0.0

    _PROTECTED = {"state","submitted_by","submitted_at","reviewed_by","reviewed_at","nonconformity_id","line_quantity","line_uom_id","line_lot_id","line_source_package_id","line_dest_package_id","name"}

    @api.model_create_multi
    def create(self, vals_list):
        defaults=self.default_get(list(self._PROTECTED))
        vals_list=[dict(defaults,**v) for v in vals_list]
        for vals in vals_list:
            if any(vals.get(k) for k in self._PROTECTED - {"state","name"}) or vals.get("state","draft") != "draft":
                raise AccessError("لا يُسمح بإنشاء فحص معتمد أو تعيين بيانات اعتماده مباشرة.")
            if vals.get("name","NEW") != "NEW":
                raise AccessError("يُولّد رقم الفحص تلقائيًا.")
            company = self.env["res.company"].browse(vals["company_id"]) if vals.get("company_id") else self.env.company
            vals["name"] = self.env["ir.sequence"].with_company(company).next_by_code("dmc.trade.quality.inspection") or "NEW"
        return super().create(vals_list)

    def _lock_records(self):
        if not self:
            return
        self.mapped('picking_id')._dmc_quality_serial_lock()
        self.flush_recordset()
        self.env.cr.execute("SELECT id FROM dmc_trade_quality_inspection WHERE id IN %s ORDER BY id FOR UPDATE", [tuple(self.ids)])
        self.invalidate_recordset()

    def write(self, vals):
        self.check_access("write")
        self._lock_records()
        if self._PROTECTED.intersection(vals):
            raise AccessError("يجب استخدام أزرار سير العمل لتغيير حالة الفحص.")
        if any(r.state != "draft" for r in self):
            # Approver may enter review notes and rejection justification only.
            if set(vals) <= {"review_notes","rejection_reason"} and all(r.state == "review" for r in self) and self.env.user.has_group(APPROVER):
                return super().write(vals)
            raise AccessError("لا يمكن تعديل فحص مقدم أو معتمد؛ أنشئ فحصًا جديدًا عند الحاجة.")
        return super().write(vals)

    def unlink(self):
        self.check_access("unlink")
        self._lock_records()
        if any(r.state != "draft" for r in self):
            raise AccessError("لا يمكن حذف سجل فحص مقدم أو معتمد.")
        return super().unlink()

    @api.onchange("move_line_id")
    def _onchange_move_line(self):
        if self.move_line_id:
            ml = self.move_line_id
            self.picking_id = ml.picking_id
            self.product_id = ml.product_id
            self.partner_id = ml.picking_id.partner_id
            self.material = ml.product_id.product_tmpl_id.dmc_trade_material or "both"
            if ml.move_id.purchase_line_id:
                self.purchase_id = ml.move_id.purchase_line_id.order_id
            if ml.move_id.sale_line_id:
                self.sale_id = ml.move_id.sale_line_id.order_id

    @api.constrains("company_id","picking_id","move_line_id","product_id","purchase_id","sale_id","partner_id","template_id","phase","material","actual_pieces","actual_net_kg","actual_volume_m3","moisture_percent")
    def _check_links(self):
        for rec in self:
            if min(rec.actual_pieces,rec.actual_net_kg,rec.actual_volume_m3,rec.moisture_percent) < 0 or rec.moisture_percent > 100:
                raise ValidationError("القياسات لا تقبل قيمة سالبة، والرطوبة بين 0 و100%.")
            if rec.template_id and (rec.template_id.phase != rec.phase or rec.template_id.material not in ("both",rec.material)):
                raise ValidationError("قالب الفحص لا يطابق المرحلة أو قطاع المادة.")
            if rec.move_line_id:
                ml=rec.move_line_id
                if not rec.picking_id or rec.picking_id != ml.picking_id or rec.product_id != ml.product_id:
                    raise ValidationError("يجب أن يطابق الصنف والحركة سطر الحركة المخزنية المحدد.")
                if rec.purchase_id and ml.move_id.purchase_line_id.order_id != rec.purchase_id:
                    raise ValidationError("سطر الحركة لا يتبع أمر الشراء المحدد.")
                if rec.sale_id and ml.move_id.sale_line_id.order_id != rec.sale_id:
                    raise ValidationError("سطر الحركة لا يتبع أمر البيع المحدد.")
            if rec.purchase_id and rec.partner_id.commercial_partner_id != rec.purchase_id.partner_id.commercial_partner_id:
                raise ValidationError("الطرف المحدد لا يطابق مورد أمر الشراء.")
            if rec.sale_id and rec.partner_id.commercial_partner_id != rec.sale_id.partner_id.commercial_partner_id:
                raise ValidationError("الطرف المحدد لا يطابق عميل أمر البيع.")
            if rec.product_id and rec.product_id.product_tmpl_id.dmc_trade_material and rec.material not in ("both",rec.product_id.product_tmpl_id.dmc_trade_material):
                raise ValidationError("قطاع الفحص لا يطابق تصنيف المادة في سجل الصنف.")

    def action_load_template(self):
        self.ensure_one()
        self.check_access("write")
        self._lock_records()
        if self.state != "draft" or not self.template_id:
            raise UserError("اختر قالب فحص في حالة المسودة.")
        self.template_id.check_access("read")
        if self.line_ids:
            raise UserError("تمت إضافة بنود سابقًا. احذف البنود من المسودة إذا أردت تغيير القالب.")
        self.write({"line_ids":[fields.Command.create({"name":l.name,"mandatory":l.mandatory,"sequence":l.sequence,"dmc_template_line_id":l.id}) for l in self.template_id.line_ids]})

    def action_submit(self):
        self.ensure_one()
        self.check_access("write")
        self._lock_records()
        if self.state != "draft":
            raise UserError("الفحص ليس في مرحلة المسودة.")
        if not self.template_id or not self.line_ids:
            raise ValidationError("حدد قالبًا وحمّل بنود الفحص أولًا.")
        expected = [(x.name,x.mandatory) for x in self.template_id.line_ids]
        actual = [(x.name,x.mandatory) for x in self.line_ids]
        if not expected or any(actual.count(x) < expected.count(x) for x in expected):
            raise ValidationError("يجب استكمال جميع بنود القالب دون حذف أو تبديل البنود الإلزامية.")
        if any(l.result == "pending" or (l.result == "na" and (l.mandatory or not l.note)) for l in self.line_ids):
            raise ValidationError("استكمل كل نتيجة؛ لا يجوز تجاوز بند إلزامي، والبند الاختياري غير المنطبق يحتاج مبررًا.")
        if self.phase in ("receipt","outbound") and not self.move_line_id:
            raise ValidationError("فحص الاستلام أو الصرف يتطلب سطر حركة مخزنية فعليًا.")
        snap={}
        if self.move_line_id:
            ml=self.move_line_id
            if ml.quantity <= 0:
                raise ValidationError("يجب تسجيل كمية فعلية موجبة على سطر الحركة.")
            snap={"line_quantity":ml.quantity,"line_uom_id":ml.product_uom_id.id,"line_lot_id":ml.lot_id.id,"line_source_package_id":ml.package_id.id,"line_dest_package_id":ml.result_package_id.id}
        return super(TradeQualityInspection,self).write({"state":"review","submitted_by":self.env.user.id,"submitted_at":fields.Datetime.now(),**snap})

    def _ensure_review(self):
        self.ensure_one()
        self.check_access("write")
        self._lock_records()
        if self.state!="review":
            raise UserError("الفحص ليس بانتظار الاعتماد.")
        if not self.env.user.has_group(APPROVER):
            raise AccessError("القرار يتطلب صلاحية اعتماد نظام الإدارة.")
        if self.submitted_by == self.env.user:
            raise AccessError("لا يجوز للفاحص اعتماد أو رفض فحصه بنفسه.")

    def _matches_line(self,ml):
        self.ensure_one()
        return (self.move_line_id==ml and self.picking_id==ml.picking_id and self.product_id==ml.product_id and self.line_uom_id==ml.product_uom_id and self.line_lot_id==ml.lot_id and self.line_source_package_id==ml.package_id and self.line_dest_package_id==ml.result_package_id and float_compare(self.line_quantity,ml.quantity,precision_rounding=ml.product_uom_id.rounding)==0)

    def action_accept(self):
        self._ensure_review()
        if any(l.result=="fail" for l in self.line_ids):
            raise ValidationError("لا يمكن قبول فحص يحتوي على بنود غير مطابقة.")
        if self.move_line_id and not self._matches_line(self.move_line_id):
            raise ValidationError("تغيرت بيانات الحركة بعد الفحص؛ يلزم فحص جديد.")
        return super(TradeQualityInspection,self).write({"state":"accepted","reviewed_by":self.env.user.id,"reviewed_at":fields.Datetime.now()})

    def action_reject(self):
        self._ensure_review()
        if not self.rejection_reason:
            raise ValidationError("وثّق سبب الرفض قبل إصدار القرار.")
        origin = self.env.ref("dmc_trade_quality.origin_trade_inspection")
        nc=self.env["mgmtsystem.nonconformity"]._dmc_create_from_inspection(self,{
            "name":"عدم مطابقة - "+self.name,
            "company_id":self.company_id.id,"partner_id":self.partner_id.id,
            "responsible_user_id":self.submitted_by.id,"manager_user_id":self.env.user.id,
            "origin_ids":[fields.Command.set(origin.ids)],
            "description":self.rejection_reason,
            "reference":self.name,"res_model":self._name,"res_id":self.id,
            "dmc_trade_inspection_id":self.id,
        })
        return super(TradeQualityInspection,self).write({"state":"rejected","reviewed_by":self.env.user.id,"reviewed_at":fields.Datetime.now(),"nonconformity_id":nc.id})


class TradeQualityLine(models.Model):
    _name = "dmc.trade.quality.line"
    _description = "نتيجة بند الفحص"
    _order = "sequence,id"
    inspection_id = fields.Many2one("dmc.trade.quality.inspection", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="inspection_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="معيار التحقق", required=True)
    mandatory = fields.Boolean(string="إلزامي", default=True)
    result = fields.Selection([("pending","لم يفحص"),("pass","مطابق"),("fail","غير مطابق"),("na","غير منطبق")], default="pending", required=True, string="النتيجة")
    note = fields.Text(string="الملاحظة / الدليل")

    def _draft_parents(self, parents):
        parents.check_access("write")
        parents._lock_records()
        if any(p.state!="draft" for p in parents):
            raise AccessError("لا يمكن تعديل بنود فحص تم تقديمه.")

    @api.model_create_multi
    def create(self, vals_list):
        defaults=self.default_get(["inspection_id"])
        vals_list=[dict(defaults,**v) for v in vals_list]
        parents=self.env["dmc.trade.quality.inspection"].browse(sorted({v["inspection_id"] for v in vals_list if v.get("inspection_id")}))
        self._draft_parents(parents)
        parents.check_access("write")
        return super().create(vals_list)

    def write(self,vals):
        parents=self.mapped("inspection_id")
        if "inspection_id" in vals:
            raise AccessError("لا يجوز نقل بند بين الفحوصات.")
        self._draft_parents(parents)
        return super().write(vals)

    def unlink(self):
        self._draft_parents(self.mapped("inspection_id"))
        return super().unlink()


class TradeNonconformity(models.Model):
    _inherit = "mgmtsystem.nonconformity"
    dmc_trade_inspection_id=fields.Many2one("dmc.trade.quality.inspection",string="فحص القطاع المرتبط",check_company=True,index=True,ondelete="restrict",readonly=True,copy=False)


class StockPicking(models.Model):
    _inherit = "stock.picking"
    dmc_trade_quality_required=fields.Boolean(string="اشتراط فحص جودة قبل الاعتماد", tracking=True)
    dmc_trade_inspection_ids=fields.One2many("dmc.trade.quality.inspection","picking_id",string="فحوصات الجودة")
    dmc_trade_inspection_count=fields.Integer(string="فحوصات الجودة",compute="_compute_dmc_trade_inspection_count")

    @api.depends("dmc_trade_inspection_ids")
    def _compute_dmc_trade_inspection_count(self):
        counts=dict(self.env["dmc.trade.quality.inspection"]._read_group([("picking_id","in",self.ids)],["picking_id"],["__count"])) if self.ids else {}
        for p in self:p.dmc_trade_inspection_count=counts.get(p,0)

    @api.model_create_multi
    def create(self,vals_list):
        default=self.default_get(["dmc_trade_quality_required"]).get("dmc_trade_quality_required",False)
        if any(v.get("dmc_trade_quality_required",default) for v in vals_list) and not self.env.user.has_group(APPROVER):
            raise AccessError("تفعيل شرط فحص الجودة يتطلب صلاحية اعتماد نظام الإدارة.")
        return super().create(vals_list)

    def write(self,vals):
        if "dmc_trade_quality_required" in vals and any(bool(vals["dmc_trade_quality_required"])!=p.dmc_trade_quality_required for p in self):
            if not self.env.user.has_group(APPROVER):
                raise AccessError("تغيير شرط فحص الجودة يتطلب صلاحية اعتماد نظام الإدارة.")
            if not vals["dmc_trade_quality_required"] and any(self.mapped("dmc_trade_quality_required")):
                raise AccessError("لا يجوز إلغاء شرط الفحص؛ استخدم استثناءً معتمدًا ومستقلًا لسطر الحركة.")
            if any(p.state in ("done","cancel") for p in self):
                raise ValidationError("لا يجوز تعديل شرط الفحص على حركة مكتملة أو ملغاة.")
        return super().write(vals)

    def action_dmc_trade_inspections(self):
        self.ensure_one()
        self.check_access("read")
        return {"type":"ir.actions.act_window","name":"فحوصات الجودة","res_model":"dmc.trade.quality.inspection","view_mode":"list,form","domain":[("picking_id","=",self.id)],"context":{"default_picking_id":self.id,"default_company_id":self.company_id.id,"default_partner_id":self.partner_id.id,"default_phase":"receipt" if self.picking_type_code=="incoming" else "outbound"}}

    def _dmc_check_quality_gate(self):
        # Read only, no privileged writes. Warehouse workers may not have access to QMS details.
        gated=self.filtered("dmc_trade_quality_required")
        for p in gated:
            if p.picking_type_code not in ("incoming","outgoing"):
                raise ValidationError("شرط فحص الجودة مخصص لحركات الاستلام والصرف الخارجي.")
            lines=p.move_line_ids.filtered(lambda l:l.quantity>0 and l.move_id.state!="cancel")
            if not lines:
                raise ValidationError("يجب تسجيل السطور والكميات الفعلية قبل اعتماد الحركة المشروطة بالفحص.")
            accepted=self.env["dmc.trade.quality.inspection"].sudo().search([("picking_id","=",p.id),("company_id","=",p.company_id.id),("state","in",["review","accepted","rejected"]),("phase","=","receipt" if p.picking_type_code=="incoming" else "outbound")],order="submitted_at desc,id desc")
            by_line={}
            for r in accepted:by_line.setdefault(r.move_line_id.id,r)
            if any(not by_line.get(l.id) or by_line[l.id].state!="accepted" or not by_line[l.id]._matches_line(l) for l in lines):
                raise ValidationError("تعذر اعتماد الحركة: يوجد سطر فعلي دون فحص جودة مقبول ومطابق لبياناته الحالية.")

    def _action_done(self):
        self._dmc_check_quality_gate()
        return super()._action_done()

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from .quality import APPROVER
MANAGER='mgmtsystem.group_mgmtsystem_manager'

class QualityPolicy(models.Model):
    _name='dmc.quality.policy'
    _description='سياسة فحص الجودة الإلزامية'
    _inherit=['mail.thread']
    _check_company_auto=True
    name=fields.Char(required=True,string='السياسة')
    company_id=fields.Many2one('res.company',required=True,default=lambda s:s.env.company,index=True,string='الشركة')
    product_id=fields.Many2one('product.product',check_company=True,string='الصنف')
    partner_id=fields.Many2one('res.partner',check_company=True,string='الطرف')
    picking_type_id=fields.Many2one('stock.picking.type',check_company=True,string='نوع العملية')
    location_id=fields.Many2one('stock.location',check_company=True,string='الموقع المصدر')
    location_dest_id=fields.Many2one('stock.location',check_company=True,string='الموقع الوجهة')
    operation=fields.Selection([('incoming','استلام'),('outgoing','صرف')],required=True,string='العملية')
    reason=fields.Text(required=True,string='مبررات السياسة')
    state=fields.Selection([('draft','مسودة'),('approved','معتمدة')],default='draft',required=True,readonly=True,tracking=True)
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المعتمد')
    approved_at=fields.Datetime(readonly=True,copy=False,string='وقت الاعتماد')
    @api.model_create_multi
    def create(self,vals_list):
        defaults=self.default_get(['state','approved_by','approved_at'])
        for vals in vals_list:
            effective=dict(defaults,**vals)
            if effective.get('state','draft')!='draft' or effective.get('approved_by') or effective.get('approved_at'):
                raise AccessError('تبدأ السياسة كمسودة فقط.')
        return super().create(vals_list)
    def write(self,vals):
        if set(vals)&{'state','approved_by','approved_at'} or any(r.state!='draft' for r in self):
            raise AccessError('لا يجوز تعديل سياسة معتمدة أو تعيين حالة اعتماد مباشرة.')
        return super().write(vals)
    def unlink(self):
        if any(r.state!='draft' for r in self): raise AccessError('لا تحذف سياسة معتمدة.')
        return super().unlink()
    def action_approve(self):
        self.ensure_one();self.check_access('write')
        self.flush_recordset();self.env.cr.execute('SELECT id FROM dmc_quality_policy WHERE id=%s FOR UPDATE',[self.id]);self.invalidate_recordset()
        if not self.env.user.has_group(MANAGER) or self.create_uid==self.env.user: raise AccessError('تتطلب السياسة اعتماد مدير مستقل عن المنشئ.')
        if self.state!='draft' or not self.reason: raise ValidationError('أكمل مبررات سياسة مسودة أولاً.')
        return super(QualityPolicy,self).write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now()})
    def _matches(self,line):
        self.ensure_one();p=line.picking_id
        return p.picking_type_code==self.operation and (not self.product_id or self.product_id==line.product_id) and (not self.partner_id or self.partner_id.commercial_partner_id==p.partner_id.commercial_partner_id) and (not self.picking_type_id or self.picking_type_id==p.picking_type_id) and (not self.location_id or self.location_id==line.location_id) and (not self.location_dest_id or self.location_dest_id==line.location_dest_id)

class QualityException(models.Model):
    _name='dmc.quality.exception'
    _description='استثناء الإفراج عن سطر مشمول بالفحص'
    _inherit=['mail.thread']
    _check_company_auto=True
    name=fields.Char(required=True,string='العنوان')
    move_line_id=fields.Many2one('stock.move.line',required=True,ondelete='restrict',check_company=True,string='سطر الحركة')
    company_id=fields.Many2one(related='move_line_id.company_id',store=True,index=True,string='الشركة')
    reason=fields.Text(required=True,string='سبب الاستثناء وأثره')
    evidence=fields.Binary(attachment=False,required=True,string='موافقة أو دليل الإفراج')
    evidence_filename=fields.Char(string='اسم المرفق')
    state=fields.Selection([('draft','مسودة'),('approved','معتمد')],default='draft',readonly=True,required=True,tracking=True)
    approved_by=fields.Many2one('res.users',readonly=True,copy=False,string='المعتمد')
    approved_at=fields.Datetime(readonly=True,copy=False,string='وقت الاعتماد')
    fingerprint=fields.Char(readonly=True,copy=False,string='بصمة السطر')
    _protected={'state','approved_by','approved_at','fingerprint'}
    @api.model_create_multi
    def create(self,vals_list):
        defaults=self.default_get(list(self._protected))
        for vals in vals_list:
            v=dict(defaults,**vals)
            if v.get('state','draft')!='draft' or any(v.get(k) for k in self._protected-{'state'}): raise AccessError('لا يسمح بإنشاء استثناء معتمد.')
        return super().create(vals_list)
    def write(self,vals):
        if self._protected.intersection(vals) or any(r.state!='draft' for r in self): raise AccessError('لا يعدّل استثناء معتمد.')
        return super().write(vals)
    def unlink(self):
        if any(r.state!='draft' for r in self): raise AccessError('لا يحذف استثناء معتمد.')
        return super().unlink()
    @api.model
    def _line_fingerprint(self,line):
        return ':'.join(map(str,[line.id,line.picking_id.id,line.product_id.id,line.product_uom_id.id,line.quantity,line.lot_id.id,line.package_id.id,line.result_package_id.id,line.location_id.id,line.location_dest_id.id]))
    def action_approve(self):
        self.ensure_one();self.check_access('write');self.move_line_id.check_access('read')
        self.move_line_id.picking_id._dmc_quality_serial_lock()
        self.flush_recordset();self.env.cr.execute('SELECT id FROM dmc_quality_exception WHERE id=%s FOR UPDATE',[self.id]);self.invalidate_recordset()
        if not self.env.user.has_group(APPROVER) or self.create_uid==self.env.user: raise AccessError('لا يعتمد منشئ الاستثناء طلبه.')
        line=self.move_line_id
        if self.state!='draft' or not self.evidence or not self.reason or line.quantity<=0 or line.picking_id.state in ('done','cancel') or line.picking_id.picking_type_code not in ('incoming','outgoing'): raise ValidationError('استثناء غير صالح أو الأدلة ناقصة.')
        return super(QualityException,self).write({'state':'approved','approved_by':self.env.uid,'approved_at':fields.Datetime.now(),'fingerprint':self._line_fingerprint(line)})

class QualityPicking(models.Model):
    _inherit='stock.picking'
    def _dmc_quality_serial_lock(self):
        if self:
            self.flush_recordset()
            self.env.cr.execute('SELECT id FROM stock_picking WHERE id IN %s ORDER BY id FOR UPDATE',[tuple(sorted(self.ids))]);self.invalidate_recordset()
    def _dmc_check_quality_gate(self):
        self._dmc_quality_serial_lock()
        for p in self:
            if p.picking_type_code not in ('incoming','outgoing'):
                if p.dmc_trade_quality_required: raise ValidationError('شرط الجودة للاستلام والصرف الخارجي.')
                continue
            lines=p.move_line_ids.filtered(lambda l:l.quantity>0 and l.move_id.state!='cancel')
            policies=self.env['dmc.quality.policy'].sudo().search([('company_id','=',p.company_id.id),('state','=','approved'),('operation','=',p.picking_type_code)])
            if p.dmc_trade_quality_required and not lines: raise ValidationError('يجب إدخال سطور الحركة الفعلية.')
            gated=lines.filtered(lambda l:p.dmc_trade_quality_required or any(policy._matches(l) for policy in policies))
            if not gated: continue
            self.env.cr.execute('SELECT id FROM stock_move_line WHERE id IN %s ORDER BY id FOR UPDATE',[tuple(sorted(gated.ids))]);gated.invalidate_recordset()
            inspections=self.env['dmc.trade.quality.inspection'].sudo().search([('picking_id','=',p.id),('company_id','=',p.company_id.id),('state','in',['review','accepted','rejected']),('phase','=','receipt' if p.picking_type_code=='incoming' else 'outbound')],order='submitted_at desc,id desc')
            latest={}
            for i in inspections: latest.setdefault(i.move_line_id.id,i)
            exceptions=self.env['dmc.quality.exception'].sudo().search([('company_id','=',p.company_id.id),('move_line_id','in',gated.ids),('state','=','approved')],order='approved_at desc,id desc')
            approved={}
            for ex in exceptions: approved.setdefault(ex.move_line_id.id,ex)
            for line in gated:
                ins=latest.get(line.id);ex=approved.get(line.id)
                if ins and ins.state=='accepted' and ins._matches_line(line): continue
                if ex and ex.fingerprint==ex._line_fingerprint(line) and (not ins or ex.approved_at>=max(ins.submitted_at,ins.reviewed_at or ins.submitted_at)): continue
                raise ValidationError('يوجد سطر مشمول بسياسة الجودة دون قبول مطابق أو استثناء مستقل صالح.')

class QualityNC(models.Model):
    _inherit='mgmtsystem.nonconformity'
    dmc_capa_effectiveness=fields.Text(string='دليل فعالية الإجراءات التصحيحية')
    dmc_capa_file=fields.Binary(attachment=False,string='مرفق تحقق الفعالية')
    dmc_capa_file_name=fields.Char(string='اسم المرفق')
    dmc_capa_reviewer_id=fields.Many2one('res.users',readonly=True,copy=False,string='مراجع الفعالية')
    dmc_capa_reviewed_at=fields.Datetime(readonly=True,copy=False,string='وقت تحقق الفعالية')
    _capa_protected={'dmc_trade_inspection_id','dmc_capa_reviewer_id','dmc_capa_reviewed_at'}
    @api.model_create_multi
    def create(self,vals_list):
        defaults=self.default_get(list(self._capa_protected))
        if any(any(dict(defaults,**v).get(k) for k in self._capa_protected) for v in vals_list): raise AccessError('إنشاء سجل عدم مطابقة مرتبط أو اعتماد فعالية يتطلب سير العمل.')
        return super().create(vals_list)
    @api.model
    def _dmc_create_from_inspection(self,inspection,vals):
        inspection.ensure_one();inspection.check_access('write')
        if inspection.state!='review' or inspection.submitted_by==self.env.user or not self.env.user.has_group(APPROVER): raise AccessError('إنشاء عدم المطابقة من قرار رفض مستقل فقط.')
        ctx={k:v for k,v in self.env.context.items() if not k.startswith('default_') and k!='is_writing'}
        clean=self.with_context(ctx)
        stage=clean._default_stage()
        if not stage or stage.state!='draft': raise ValidationError('لم تهيأ مرحلة المسودة.')
        return super(QualityNC,clean).create([dict(vals,dmc_trade_inspection_id=inspection.id,stage_id=stage.id,closing_date=False,analysis=False,action_comments=False,evaluation_comments=False,immediate_action_id=False,action_ids=[fields.Command.clear()],cause_ids=[fields.Command.clear()])])
    def write(self,vals):
        if self._capa_protected.intersection(vals): raise AccessError('لا تعدّل رابط الفحص أو اعتماد الفعالية.')
        linked=self.filtered('dmc_trade_inspection_id')
        if linked:
            if set(vals)&{'company_id','res_model','res_id','reference','state','closing_date'}: raise AccessError('لا تعدّل هوية حالة الجودة أو حالة الإغلاق مباشرة.')
            if any(r.state=='done' for r in linked) and set(vals)&{'stage_id','cause_ids','severity_id','analysis','action_ids','immediate_action_id','evaluation_comments','dmc_capa_effectiveness','dmc_capa_file','dmc_capa_file_name','responsible_user_id','manager_user_id','description'}: raise AccessError('تم إغلاق الحالة؛ يحتفظ بسجلها.')
            if vals.get('stage_id') and self.env['mgmtsystem.nonconformity.stage'].browse(vals['stage_id']).state=='done': raise AccessError('إغلاق حالة الجودة من زر تحقق الفعالية المستقل.')
        return super().write(vals)
    def action_dmc_capa_close(self):
        self.ensure_one();self.check_access('write')
        self.flush_recordset();self.env.cr.execute('SELECT id FROM mgmtsystem_nonconformity WHERE id=%s FOR UPDATE',[self.id]);self.invalidate_recordset()
        if not self.env.user.has_group(APPROVER) or self.env.user in (self.create_uid|self.responsible_user_id|self.action_ids.user_id|self.immediate_action_id.user_id): raise AccessError('يلزم اعتماد فعالية مستقل عن المنشئ والمسؤول ومُنفذي الإجراء.')
        if self.state!='open' or not self.dmc_trade_inspection_id or not self.cause_ids or not self.severity_id or not self.analysis or not self.evaluation_comments or not self.dmc_capa_effectiveness or not self.dmc_capa_file or not self.action_ids.filtered(lambda a:a.type_action=='correction') or any(not a.stage_id.is_ending or not a.date_deadline for a in (self.action_ids|self.immediate_action_id)): raise ValidationError('يلزم تحقيق السبب والشدة وإجراءات تصحيحية مؤرخة ومكتملة ودليل فعالية.')
        stage=self.env['mgmtsystem.nonconformity.stage'].search([('state','=','done')],limit=1)
        if not stage: raise ValidationError('لم تهيأ مرحلة الإغلاق.')
        return super(QualityNC,self.with_context(is_writing=True)).write({'stage_id':stage.id,'closing_date':fields.Datetime.now(),'dmc_capa_reviewer_id':self.env.uid,'dmc_capa_reviewed_at':fields.Datetime.now()})

class QualityNCStage(models.Model):
    _inherit='mgmtsystem.nonconformity.stage'
    def write(self,vals):
        if 'state' in vals and any(r.state!=vals['state'] for r in self) and self.env['mgmtsystem.nonconformity'].sudo().search_count([('dmc_trade_inspection_id','!=',False),('stage_id','in',self.ids)]):
            raise AccessError('لا تعدّل نوع مرحلة مستخدمة في سجلات جودة.')
        return super().write(vals)

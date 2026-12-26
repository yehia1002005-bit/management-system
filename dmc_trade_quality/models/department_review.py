# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from .audit import lock, guard_initial_defaults, CONFIG


class Company(models.Model):
    _inherit = 'res.company'

    dmc_require_process_review = fields.Boolean(
        string='إلزام مصفوفة مراجعة العمليات',
        help='يلزم تقييم كل مجال تدقيق نشط ومنطبق على نشاط الشركة، قبل تقديم محضر المراجعة المؤسسية. فعّل بعد اعتماد النطاق والسياسة.')


class ConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dmc_require_process_review = fields.Boolean(related='company_id.dmc_require_process_review', readonly=False)


class ManagementReview(models.Model):
    _inherit = 'mgmtsystem.review'

    dmc_process_review_ids = fields.One2many('dmc.review.process.coverage', 'review_id', string='مصفوفة مراجعة العمليات', copy=False)
    dmc_process_review_required = fields.Boolean(readonly=True, copy=False, string='مراجعة العمليات إلزامية لهذا المحضر')
    dmc_process_review_count = fields.Integer(compute='_compute_process_coverage', string='المجالات المحددة')
    dmc_process_review_completed = fields.Integer(compute='_compute_process_coverage', string='المجالات المقيمة')

    @api.depends('dmc_process_review_ids', 'dmc_process_review_ids.status')
    def _compute_process_coverage(self):
        for rec in self:
            rec.dmc_process_review_count = len(rec.dmc_process_review_ids)
            rec.dmc_process_review_completed = len(rec.dmc_process_review_ids.filtered(lambda x: x.status != 'pending'))

    @api.model_create_multi
    def create(self, vals_list):
        guard_initial_defaults(self, vals_list, {'dmc_process_review_required': False, 'dmc_process_review_ids': False})
        if any(v.get('dmc_process_review_required') or v.get('dmc_process_review_ids') for v in vals_list):
            raise AccessError('تهيئة مصفوفة مراجعة العمليات من خلال الزر المخصص فقط.')
        records = super().create(vals_list)
        for rec in records.filtered(lambda r: r.dmc_managed and r.company_id.dmc_require_process_review):
            super(ManagementReview, rec).write({'dmc_process_review_required': True})
        return records

    def write(self, vals):
        self.check_access('write')
        lock(self)
        if 'dmc_process_review_required' in vals or 'dmc_process_review_ids' in vals:
            raise AccessError('نطاق مراجعة العمليات محفوظ، حدّث مصفوفته من خلال الزر المخصص.')
        if 'company_id' in vals and any(r.dmc_process_review_ids or r.dmc_process_review_required for r in self):
            raise AccessError('لا تغير الشركة بعد تحديد نطاق مراجعة العمليات.')
        return super().write(vals)

    def _expected_review_processes(self):
        self.ensure_one()
        return self.env['dmc.audit.process'].with_context(active_test=True).search([
            ('active', '=', True), ('dmc_sector', 'in', self.company_id.dmc_active_sectors())
        ])

    def action_dmc_initialize_process_review(self):
        self.ensure_one()
        self.check_access('write')
        lock(self)
        if (not self.dmc_managed or self.dmc_stage != 'draft'
                or self.dmc_prepared_by != self.env.user or not self.env.user.has_group(CONFIG)
                or self.company_id not in self.env.companies):
            raise AccessError('تهيئة المصفوفة لمعد محضر المراجعة في الشركة المخولة وهو في المسودة.')
        expected = self._expected_review_processes()
        if not expected:
            raise ValidationError('لا توجد مجالات تدقيق نشطة في نطاق الشركة.')
        missing = expected - self.dmc_process_review_ids.process_id
        self.env['dmc.review.process.coverage']._create_for_review(self, missing)
        super(ManagementReview, self).write({'dmc_process_review_required': True})
        return self.action_dmc_open_process_review()

    def action_dmc_open_process_review(self):
        self.ensure_one()
        self.check_access('read')
        if not self.dmc_managed or not self.env.user.has_group(CONFIG):
            raise AccessError('المصفوفة لمديري المراجعة المؤسسية فقط.')
        return {
            'type': 'ir.actions.act_window', 'name': 'مصفوفة مراجعة الإدارات والعمليات',
            'res_model': 'dmc.review.process.coverage', 'view_mode': 'list,form',
            'domain': [('review_id', '=', self.id)], 'target': 'current',
            'context': {'create': False, 'delete': False},
        }

    def _check_structured_review(self):
        result = super()._check_structured_review()
        for rec in self:
            if not (rec.dmc_process_review_required or rec.company_id.dmc_require_process_review
                    or rec.dmc_process_review_ids):
                continue
            lines = rec.dmc_process_review_ids
            if not lines or rec._expected_review_processes() - lines.process_id:
                raise ValidationError('استكمل مصفوفة جميع مجالات التدقيق النشطة. استخدم تهيئة / تحديث المصفوفة.')
            for line in lines:
                line._validate_disposition()
        return result


class ReviewProcessCoverage(models.Model):
    _name = 'dmc.review.process.coverage'
    _description = 'مصفوفة تقييم الإدارات والعمليات في المراجعة'
    _order = 'process_code,id'
    _rec_name = 'process_name'

    review_id = fields.Many2one('mgmtsystem.review', required=True, index=True, readonly=True, ondelete='restrict', string='المحضر')
    company_id = fields.Many2one(related='review_id.company_id', store=True, index=True)
    review_stage = fields.Selection(related='review_id.dmc_stage', string='مرحلة المحضر')
    process_id = fields.Many2one('dmc.audit.process', required=True, readonly=True, ondelete='restrict', string='مجال التدقيق')
    process_code = fields.Char(required=True, readonly=True, string='رمز المجال عند التهيئة')
    process_name = fields.Char(required=True, readonly=True, string='المجال عند التهيئة')
    status = fields.Selection([
        ('pending', 'لم يقيّم'), ('satisfactory', 'مراجعة مكتملة دون قصور يستوجب إجراء'),
        ('action', 'قصور يتطلب إجراء'), ('data_gap', 'أدلة غير كافية'),
        ('na', 'غير منطبق بمبرر')], required=True, default='pending', string='نتيجة المراجعة')
    owner_id = fields.Many2one('res.users', string='مسؤول الإدارة')
    evidence_ref = fields.Char(string='مرجع دليل غير سري',
        help='وثّق مرجع التقرير المعتمد، وليس أسماء الموظفين أو الرواتب أو تفاصيل حسابات العملاء أو البيانات الشخصية.')
    summary = fields.Text(string='ملخص النتيجة الرقابية غير السري')
    decision_id = fields.Many2one('mgmtsystem.review.line', ondelete='restrict', string='قرار المراجعة المرتبط')
    _unique_process = models.Constraint('UNIQUE(review_id, process_id)', 'كل مجال يظهر مرة واحدة في المحضر.')
    _unique_decision = models.Constraint('UNIQUE(review_id, decision_id)', 'خصص قرارًا مستقلًا لكل مجال.')

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError('تولد سطور المصفوفة من نطاق المحضر المعتمد فقط.')

    @api.model
    def _create_for_review(self, review, processes):
        review.ensure_one()
        review.check_access('write')
        if not review.dmc_managed or review.dmc_stage != 'draft' or review.dmc_prepared_by != self.env.user:
            raise AccessError('لا تهيئ مصفوفة خارج المسودة الخاصة بمعد المحضر.')
        if processes - review._expected_review_processes():
            raise AccessError('المجال خارج نطاق الشركة.')
        if processes:
            return super().create([{
                'review_id': review.id, 'process_id': p.id, 'process_code': p.code,
                'process_name': p.name, 'status': 'pending', 'owner_id': False,
                'evidence_ref': False, 'summary': False, 'decision_id': False,
            } for p in processes])
        return self.browse()

    def write(self, vals):
        self.check_access('write')
        parents = self.review_id
        parents.check_access('write')
        lock(parents)
        lock(self)
        if set(vals) - {'status', 'owner_id', 'evidence_ref', 'summary', 'decision_id'}:
            raise AccessError('لا تغير هوية مجال المراجعة المسجل.')
        if any(r.review_id.dmc_stage != 'draft' or r.review_id.dmc_prepared_by != self.env.user
               or r.company_id not in self.env.companies for r in self):
            raise AccessError('تقييم المجالات لمعد المحضر قبل تقديمه فقط.')
        out = super().write(vals)
        for r in self:
            if r.owner_id and r.company_id not in r.owner_id.company_ids:
                raise ValidationError('مسؤول الإدارة يجب أن يكون مخولًا للشركة.')
            if r.decision_id and r.decision_id.review_id != r.review_id:
                raise ValidationError('اربط قرارًا من المحضر نفسه.')
        return out

    def unlink(self):
        raise AccessError('لا تحذف مجالًا من نطاق المراجعة؛ سجل عدم الانطباق بمبرر.')

    def _validate_disposition(self):
        self.ensure_one()
        if self.status == 'pending' or not self.owner_id or not (self.evidence_ref or '').strip() or not (self.summary or '').strip() or not self.decision_id:
            raise ValidationError('استكمل تقييم المجال %s، المسؤول والمرجع والملخص والقرار.' % self.process_code)
        if self.company_id not in self.owner_id.company_ids or self.decision_id.review_id != self.review_id:
            raise ValidationError('المسؤول أو القرار خارج نطاق المراجعة.')
        decision = self.decision_id
        if self.status in ('action', 'data_gap') and decision.dmc_decision_kind != 'action':
            raise ValidationError('القصور أو نقص الأدلة يتطلب إجراءً ذا مسؤول وموعد، وليس قبولًا ضمنيًا.')
        if self.status == 'na' and decision.dmc_decision_kind != 'no_action':
            raise ValidationError('عدم الانطباق يتطلب قرارًا مسببًا بعدم اتخاذ إجراء.')
        if decision.dmc_decision_kind == 'risk_accept' and decision.dmc_risk_id.process_id != self.process_id:
            raise ValidationError('قبول الخطر يجب أن يتعلق بمجال المراجعة نفسه.')
        decision._validate_review_decision()

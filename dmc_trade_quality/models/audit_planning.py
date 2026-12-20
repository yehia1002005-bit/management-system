# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from datetime import datetime,time,timedelta
from odoo import api,fields,models
from odoo.exceptions import AccessError,ValidationError
from .audit import lock,MANAGER,AUDITOR,CONFIG

class AuditProgramPlan(models.Model):
    _inherit='dmc.audit.program'
    dmc_plan_auditor_ids=fields.Many2many('res.users','dmc_program_planning_auditor_rel',string='فريق التدقيق للتخطيط الآلي')
    dmc_plan_reviewer_id=fields.Many2one('res.users',string='المراجع المستقل للخطة المقترحة')
    dmc_plan_days=fields.Integer(default=5,string='أيام تقويمية لكل مهمة')
    dmc_plan_risk_min=fields.Integer(default=12,string='حد الخطر المتبقي للأولوية')
    dmc_plan_note=fields.Text(readonly=True,copy=False,string='نتيجة اقتراح الخطة')
    def action_dmc_propose_plan(self):
        self.ensure_one();self.check_access('write');lock(self)
        if self.state!='draft' or not self.env.user.has_group(CONFIG):
            raise AccessError('اقتراح مهام التدقيق للبرنامج المسودة فقط بواسطة مدير التدقيق.')
        if not (self.dmc_plan_auditor_ids and self.dmc_plan_reviewer_id and self.dmc_risk_ids and 1<=self.dmc_plan_risk_min<=25 and 1<=self.dmc_plan_days<=90):
            raise ValidationError('حدد فريقًا ومراجعًا مستقلًا ومخاطر معتمدة ومددًا وحدودًا صحيحة.')
        team=self.dmc_plan_auditor_ids;reviewer=self.dmc_plan_reviewer_id
        if reviewer in team or any(self.company_id not in u.company_ids or not u.with_user(u).has_group(AUDITOR) for u in team) or self.company_id not in reviewer.company_ids or not reviewer.with_user(reviewer).has_group(MANAGER):
            raise ValidationError('راجع صلاحيات الشركة والفصل بين فريق التدقيق والمراجع.')
        risks=self.dmc_risk_ids
        if any(r.company_id!=self.company_id or r.state!='approved' for r in risks):
            raise ValidationError('تقييمات المخاطر يجب أن تكون معتمدة في الشركة نفسها.')
        eligible=risks.filtered(lambda r:r.residual_score>=self.dmc_plan_risk_min and r.process_id.active and r.sector in self.company_id.dmc_active_sectors())
        existing=self.engagement_ids.dmc_process_id
        # Sequential calendar-day planning avoids overlapping the same team.
        start=max([self.date_from]+[a.dmc_planned_end+timedelta(days=1) for a in self.engagement_ids if a.dmc_planned_end])
        grouped=eligible.grouped('process_id')
        ranked=sorted(grouped.items(),key=lambda row:(-max(row[1].mapped('residual_score')),row[0].code))
        skipped=[];created=[]
        for process,items in ranked:
            if process in existing:continue
            owners=items.owner_id
            if owners & (team|reviewer) or any(self.company_id not in u.company_ids for u in owners):
                skipped.append(process.code+': تعارض استقلال أو صلاحية مالك الخطر');continue
            stop=start+timedelta(days=self.dmc_plan_days-1)
            if stop>self.date_to:
                skipped.append(process.code+': موارد زمنية غير كافية');continue
            worst=items.sorted(lambda r:(-r.residual_score,r.id))[0]
            criteria='\n'.join(process.control_ids.filtered('active').mapped('reference'))
            if not criteria:
                skipped.append(process.code+': لا ضوابط نشطة');continue
            audit=self.env['mgmtsystem.audit'].create({'name':(process.code+' - '+process.name)[:50],'company_id':self.company_id.id,
                'dmc_program_id':self.id,'dmc_process_id':process.id,'date':datetime.combine(start,time(hour=9)),'dmc_planned_end':stop,
                'user_id':reviewer.id,'dmc_reviewer_id':reviewer.id,'auditor_user_ids':[fields.Command.set(team.ids)],
                'auditee_user_ids':[fields.Command.set(owners.ids)],'dmc_objective':process.objective,
                'dmc_scope':'اقتراح مبني على المخاطر المعتمدة: '+', '.join(items.mapped('name'))+'؛ راجع النطاق والفروع والمجتمع والعينة قبل الاعتماد.',
                'dmc_criteria':criteria,'dmc_likelihood':worst.residual_likelihood,'dmc_impact':worst.residual_impact})
            audit.action_dmc_load()
            created.append(process.code);start=stop+timedelta(days=1)
        excluded=(risks-eligible).process_id.mapped('code')
        note='مهام مسودة مقترحة: '+(', '.join(created) or 'لا جديد')+'\nضوابط خارج الحد أو القطاع: '+(', '.join(excluded) or 'لا يوجد')+'\nمتطلبات مراجعة: '+('; '.join(skipped) or 'لا يوجد')+'\nهذه خطة مقترحة فقط؛ يلزم اعتماد مستقل وموافقة المجلس والموارد.'
        self.write({'dmc_plan_note':note})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','target':'current'}

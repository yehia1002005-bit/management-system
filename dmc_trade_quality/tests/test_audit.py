from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

@tagged('post_install','-at_install')
class TestCorporateAudit(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c=cls.env.company
        cls.auditor=new_test_user(cls.env,login='dmc_corp_auditor',groups='base.group_user,mgmtsystem.group_mgmtsystem_auditor',company_id=c.id)
        cls.auditee=new_test_user(cls.env,login='dmc_corp_auditee',groups='base.group_user,mgmtsystem.group_mgmtsystem_user',company_id=c.id)
        cls.reviewer=new_test_user(cls.env,login='dmc_corp_reviewer',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=c.id)
        cls.outsider=new_test_user(cls.env,login='dmc_corp_outsider',groups='base.group_user,mgmtsystem.group_mgmtsystem_auditor',company_id=c.id)
        cls.process=cls.env.ref('dmc_trade_quality.audit_process_inv')
        today=fields.Date.context_today(cls.env['dmc.audit.program'])
        cls.program=cls.env['dmc.audit.program'].create({'name':'QA programme','company_id':c.id,'date_from':today,'date_to':today+timedelta(days=30),'objective':'QA scope','risk_basis':'risk assessment','exclusions':'QA selected process only'})
        cls.audit=cls.env['mgmtsystem.audit'].create({'name':'QA inventory engagement','company_id':c.id,'dmc_program_id':cls.program.id,'dmc_process_id':cls.process.id,'date':fields.Datetime.now(),'dmc_planned_end':today+timedelta(days=15),'user_id':cls.reviewer.id,'auditor_user_ids':[fields.Command.set(cls.auditor.ids)],'auditee_user_ids':[fields.Command.set(cls.auditee.ids)],'dmc_reviewer_id':cls.reviewer.id,'dmc_objective':'QA audit objective','dmc_scope':'QA inventory sample','dmc_criteria':'Approved QA controls','dmc_likelihood':4,'dmc_impact':5})
        cls.audit.action_dmc_load()
    def _start(self):
        self.program.with_user(self.reviewer).action_approve()
        audit=self.audit.with_user(self.auditor)
        audit.action_dmc_start()
        return audit
    def _results(self,a):
        a.line_ids.write({'dmc_result':'pass','comments':'QA test actual outcome','dmc_population':10,'dmc_sample':3,'dmc_evidence_ref':'QA workpaper'})
        a.write({'dmc_summary':'QA conclusion, limited scope'})
    def test_01_catalog_and_plan(self):
        self.assertEqual(self.env['dmc.audit.process'].search_count([]),21)
        self.assertEqual(self.env['dmc.audit.control'].search_count([]),126)
        self.assertEqual(len(self.audit.line_ids),6)
        self.assertEqual(self.audit.dmc_risk_score,20)
        self.assertEqual(self.audit.dmc_risk_level,'critical')
        with self.assertRaises(AccessError):self.program.action_approve()
        with self.assertRaises(ValidationError):self.audit.with_user(self.auditor).action_dmc_start()
        with self.assertRaises(ValidationError):self.audit.action_dmc_load()
    def test_02_independent_review_and_locked_audit(self):
        a=self._start()
        with self.assertRaises(AccessError):a.write({'state':'done'})
        with self.assertRaises(AccessError):a.write({'dmc_scope':'alter approved scope'})
        with self.assertRaises(ValidationError):a.action_dmc_submit()
        self._results(a)
        a.action_dmc_submit()
        with self.assertRaises(AccessError):a.button_close()
        with self.assertRaises(AccessError):a.line_ids[0].write({'comments':'altered evidence'})
        a.with_user(self.reviewer).button_close()
        self.assertEqual(a.state,'done')
        self.assertEqual(a.dmc_stage,'issued')
        self.assertEqual(a.dmc_issued_by,self.reviewer)
        self.program.with_user(self.reviewer).action_close()
        self.assertEqual(self.program.state,'done')
    def test_03_finding_native_record_and_followup(self):
        a=self._start();self._results(a)
        line=a.line_ids[0]
        line.write({'dmc_result':'fail','comments':'QA count variance','dmc_cause':'QA cause','dmc_effect':'QA loss','dmc_recommendation':'QA reconcile','dmc_severity':'high','dmc_owner_id':self.auditee.id,'dmc_due_date':fields.Date.today()+timedelta(days=10)})
        with self.assertRaises(ValidationError):a.action_dmc_submit()
        line.action_dmc_finding()
        nc=line.dmc_finding_id
        self.assertTrue(nc)
        self.assertIn(a,nc.audit_ids)
        self.assertIn(nc,a.nonconformity_ids)
        self.assertEqual(nc.dmc_audit_severity,'high')
        self.assertEqual(nc.responsible_user_id,self.auditee)
        with self.assertRaises(ValidationError):line.action_dmc_finding()
        with self.assertRaises(AccessError):nc.write({'description':'changed'})
        a.action_dmc_submit();a.with_user(self.reviewer).button_close()
        self.assertEqual(a.dmc_open_findings,1)
    def test_04_security_and_sample_validation(self):
        a=self._start()
        self.assertFalse(self.env['mgmtsystem.audit'].with_user(self.outsider).search([('id','=',a.id)]))
        self.assertFalse(self.env['mgmtsystem.verification.line'].with_user(self.outsider).search([('audit_id','=',a.id)]))
        self._results(a)
        a.line_ids[0].write({'dmc_sample':11})
        with self.assertRaises(ValidationError):a.action_dmc_submit()
        a.line_ids[0].write({'dmc_sample':3,'dmc_result':'na','dmc_evidence_ref':False})
        with self.assertRaises(ValidationError):a.action_dmc_submit()
        a.line_ids[0].write({'dmc_evidence_ref':'QA not applicable basis'})
        a.action_dmc_submit()
        a.with_user(self.reviewer).action_dmc_return()
        self.assertEqual(a.dmc_stage,'fieldwork')
    def test_05_separation_and_legacy_preservation(self):
        with self.assertRaises(ValidationError):self.audit.write({'auditee_user_ids':[fields.Command.link(self.auditor.id)]})
        old=self.env['mgmtsystem.audit'].create({'name':'QA legacy audit','company_id':self.env.company.id,'user_id':self.env.user.id})
        old.button_close()
        self.assertEqual(old.state,'done')
    def test_06_audit_report_rendering(self):
        a=self._start();self._results(a);a.action_dmc_submit();a.with_user(self.reviewer).button_close()
        html,fmt=self.env['ir.actions.report']._render_qweb_html('dmc_trade_quality.report_corporate_audit',[a.id])
        self.assertEqual(fmt,'html')
        self.assertIn('تقرير التدقيق الداخلي',html.decode())
        self.assertIn(a.reference,html.decode())
        self.assertIn('INV-01',html.decode())
        self.assertNotIn('مسودة / ليس تقريرًا معتمدًا',html.decode())

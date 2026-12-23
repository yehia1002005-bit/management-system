from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

@tagged('post_install','-at_install')
class TestERM(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c=cls.env.company; cls.today=fields.Date.today()
        def user(login,role):
            return new_test_user(cls.env,login=login,groups='base.group_user,dmc_trade_quality.group_dmc_risk_'+role,company_id=c.id)
        cls.maker=user('qa_erm_maker','officer'); cls.reviewer=user('qa_erm_review','reviewer')
        cls.committee=user('qa_erm_committee','committee'); cls.outsider=user('qa_erm_outside','officer')
        cls.process=cls.env.ref('dmc_trade_quality.audit_process_inv')
    def _policy(self):
        p=self.env['dmc.erm.appetite'].with_user(self.maker).create({
            'name':'QA appetite','category':'inventory','version':'A1','objective':'QA control goal',
            'warning_score':8,'maximum_score':10,'date_from':self.today-timedelta(days=2),
            'date_to':self.today+timedelta(days=30),'evidence_ref':'QA approved decision'})
        p.action_submit()
        with self.assertRaises(AccessError):p.with_user(self.reviewer).action_approve()
        p.with_user(self.committee).action_approve()
        return p
    def _risk(self, p=None, residual=20, inherent=20):
        vals={'name':'QA corporate risk','company_id':self.env.company.id,'process_id':self.process.id,
              'risk_event':'QA stock exposure','owner_id':self.maker.id,'appetite':'QA approved boundaries',
              'inherent_likelihood':4,'inherent_impact':inherent//4,
              'residual_likelihood':4,'residual_impact':residual//4,
              'response':'accept','response_plan':'QA response','review_due':self.today+timedelta(days=10),
              'dmc_risk_category':'inventory','dmc_risk_evidence':'QA source','dmc_risk_indicator':'QA threshold'}
        if p:vals['dmc_erm_appetite_id']=p.id
        return self.env['dmc.audit.risk'].with_user(self.maker).create(vals)
    def test_appetite_and_independent_exception(self):
        p=self._policy()
        r=self._risk(p)
        with self.assertRaises(AccessError):r.with_user(self.outsider).check_access('read')
        self.assertEqual(r.dmc_erm_appetite_status,'above')
        with self.assertRaises(ValidationError):r.with_user(self.reviewer).action_approve()
        e=self.env['dmc.erm.exception'].with_user(self.maker).create({
            'name':'QA exceptional acceptance','risk_id':r.id,'policy_id':p.id,'accepted_score':20,
            'risk_owner_id':self.maker.id,'expiry':self.today+timedelta(days=10),'rationale':'QA mitigation pending','evidence_ref':'QA committee reference'})
        e.action_submit()
        e.with_user(self.committee).action_approve()
        with self.assertRaises(ValidationError):r.with_user(self.committee).action_approve()
        r.with_user(self.reviewer).action_approve()
        self.assertEqual(r.state,'approved')
        with self.assertRaises(AccessError):p.with_user(self.committee).write({'maximum_score':25})
        self.assertFalse(self.maker.has_group('account.group_account_manager'))
        self.assertFalse(self.maker.has_group('hr.group_hr_manager'))
    def test_lower_risk_cannot_use_untested_controls_and_policy_enforcement(self):
        r=self._risk(residual=8)
        with self.assertRaises(ValidationError):r.with_user(self.reviewer).action_approve()
        self.env.company.dmc_erm_enforce_appetite=True
        r=self._risk()
        with self.assertRaises(ValidationError):r.with_user(self.reviewer).action_approve()
    def test_treatment_result_immutable_and_independent(self):
        r=self._risk()
        r.with_user(self.reviewer).action_approve()
        t=self.env['dmc.erm.treatment'].with_user(self.maker).create({
            'name':'QA treatment','risk_id':r.id,'date_due':self.today-timedelta(days=1),
            'action_plan':'QA action and success criterion','target_score':8})
        self.assertTrue(t.overdue)
        with self.assertRaises(ValidationError):t.action_submit()
        t.write({'effective_date':self.today,'outcome':'ineffective','effectiveness_notes':'QA failed action','evidence_ref':'QA verified source'})
        t.action_submit()
        with self.assertRaises(AccessError):t.action_approve()
        t.with_user(self.reviewer).action_approve()
        self.assertEqual(t.state,'approved')
        self.assertEqual(r.residual_score,20)
        with self.assertRaises(AccessError):t.write({'outcome':'effective'})
    def test_exception_does_not_authorize_modified_risk(self):
        p=self._policy(); r=self._risk(p)
        e=self.env['dmc.erm.exception'].with_user(self.maker).create({
            'name':'QA exception fingerprint','risk_id':r.id,'policy_id':p.id,'accepted_score':20,
            'risk_owner_id':self.maker.id,'expiry':self.today+timedelta(days=10),'rationale':'QA acceptance','evidence_ref':'QA committee decision'})
        e.action_submit(); e.with_user(self.committee).action_approve()
        self.assertTrue(e.risk_fingerprint)
        r.write({'risk_event':'QA changed event, same score'})
        with self.assertRaises(ValidationError):r.with_user(self.reviewer).action_approve()
    def _approve(self, r):
        r.action_submit();r.with_user(self.reviewer).action_approve();return r
    def test_kri_thresholds_and_due(self):
        r=self._risk();r.with_user(self.reviewer).action_approve()
        k=self.env['dmc.erm.kri'].with_user(self.maker).create({
            'name':'QA risk indicator','risk_id':r.id,'code':'QA-KRI-1','source_definition':'QA source population',
            'unit':'%','direction':'higher','warning':5,'critical':10,'frequency_days':7,
            'first_due':self.today-timedelta(days=1),'evidence_ref':'QA indicator method'})
        self._approve(k);self.assertTrue(k.overdue);self.assertEqual(k.monitoring_status,'unavailable')
        reading=self.env['dmc.erm.kri.reading'].with_user(self.maker).create({
            'name':'QA reading','kri_id':k.id,'reading_date':self.today,'measured_value':10,'method':'QA observation',
            'evidence_ref':'QA measured source'})
        self.assertEqual(reading.result,'critical')
        with self.assertRaises(ValidationError):reading.action_submit()
        reading.write({'response':'QA escalation','action_owner_id':self.maker.id,'action_due':self.today+timedelta(days=2)})
        self._approve(reading);self.assertEqual(k.monitoring_status,'critical')
        self.assertFalse(k.overdue)
        with self.assertRaises(AccessError):reading.write({'measured_value':1})
    def test_compliance_incident_continuity(self):
        r=self._risk();r.with_user(self.reviewer).action_approve()
        t=self.env['dmc.erm.treatment'].with_user(self.maker).create({
            'name':'QA remedy','risk_id':r.id,'date_due':self.today+timedelta(days=1),'target_score':8,'action_plan':'QA remediation plan'})
        o=self.env['dmc.erm.obligation'].with_user(self.maker).create({
            'name':'QA compliance obligation','category':'legal','code':'QA-OBL','authority':'QA reference',
            'requirement':'QA test','scope':'QA case only','process_id':self.process.id,'first_due':self.today-timedelta(days=2),
            'frequency_days':30,'evidence_ref':'QA obligation source'})
        self._approve(o);self.assertEqual(o.latest_result,'unverified');self.assertTrue(o.overdue)
        c=self.env['dmc.erm.compliance.check'].with_user(self.maker).create({
            'name':'QA compliance check','obligation_id':o.id,'check_date':self.today,'result':'noncompliant',
            'findings':'QA sample noncompliance','evidence_ref':'QA findings'})
        with self.assertRaises(ValidationError):c.action_submit()
        c.write({'treatment_id':t.id});self._approve(c);self.assertEqual(o.latest_result,'noncompliant')
        incident=self.env['dmc.erm.incident'].with_user(self.maker).create({
            'name':'QA incident','incident_type':'loss','category':'inventory','risk_id':r.id,'incident_date':self.today,
            'severity':'high','description':'QA event','containment':'QA immediate action','root_cause':'QA analysis',
            'has_loss':True,'loss_amount':100,'evidence_ref':'QA loss inventory evidence'})
        with self.assertRaises(ValidationError):incident.action_submit()
        incident.write({'treatment_id':t.id});self._approve(incident)
        b=self.env['dmc.erm.continuity.plan'].with_user(self.maker).create({
            'name':'QA plan','process_id':self.process.id,'version':'V1','criticality':'high','business_impact':'QA impact',
            'dependencies':'QA dependencies','maximum_outage_minutes':60,'rto_minutes':30,'rpo_minutes':10,
            'recovery_strategy':'QA restore','communications':'QA internal contacts','next_test_due':self.today,
            'evidence_ref':'QA approved plan'})
        self._approve(b)
        test=self.env['dmc.erm.continuity.test'].with_user(self.maker).create({
            'name':'QA exercise','plan_id':b.id,'test_date':self.today,'scenario':'QA restore',
            'observed_rto':45,'observed_rpo':5,'findings':'QA missed RTO','evidence_ref':'QA drill record'})
        self.assertEqual(test.result,'fail')
        with self.assertRaises(ValidationError):test.action_submit()
        test.write({'treatment_id':t.id});self._approve(test)
    def test_finance_followup_privacy(self):
        c=self.env.company
        fadmin=new_test_user(self.env,login='qa_erm_followup_fin',groups='base.group_user,account.group_account_manager,mgmtsystem.group_mgmtsystem_user_manager',company_id=c.id)
        grcadmin=new_test_user(self.env,login='qa_erm_followup_nonfin',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=c.id)
        p=self.env['res.partner'].create({'name':'QA sensitive receivable'})
        ar=self.env['account.account'].create({'name':'QA receivable ERM','code':'98765096','account_type':'asset_receivable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        eq=self.env['account.account'].create({'name':'QA counterpart ERM','code':'98765097','account_type':'equity','company_ids':[fields.Command.set(c.ids)]})
        journal=self.env['account.journal'].create({'name':'QA ERM follow-up','code':'QERF','type':'general','company_id':c.id})
        m=self.env['account.move'].create({'journal_id':journal.id,'date':self.today,'line_ids':[
            fields.Command.create({'name':'QA receivable','account_id':ar.id,'partner_id':p.id,'debit':100,'date_maturity':self.today-timedelta(days=10)}),
            fields.Command.create({'name':'QA counter','account_id':eq.id,'credit':100})]})
        m.action_post()
        case=self.env['dmc.collection.case'].with_user(fadmin).create({'move_line_id':m.line_ids.filtered(lambda l:l.account_id==ar).id,
            'assigned_id':fadmin.id,'next_followup':self.today-timedelta(days=1),'promise_date':self.today-timedelta(days=2),
            'promise_amount':20,'note':'QA follow up'})
        signals=self.env['dmc.audit.followup.signal'].with_user(fadmin)
        signals._refresh(c.with_user(fadmin))
        private=signals.search([('company_id','=',c.id),('kind','in',['collection','promise']),('source_id','=',case.id)])
        self.assertEqual(len(private),2)
        self.assertFalse(private.with_user(grcadmin).search([('id','in',private.ids)]))
        with self.assertRaises(AccessError): private.with_user(grcadmin).read(['name','due'])

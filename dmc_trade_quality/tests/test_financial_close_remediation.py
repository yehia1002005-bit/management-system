from datetime import timedelta
import base64
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install','-at_install')
class TestFinancialCloseRemediation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c=cls.env.company
        groups='base.group_user,account.group_account_manager,mgmtsystem.group_mgmtsystem_user_manager'
        cls.maker=new_test_user(cls.env,login='qa_close_policy_maker112',groups=groups,company_id=c.id)
        cls.approver=new_test_user(cls.env,login='qa_close_policy_approve112',groups=groups,company_id=c.id)
        cls.day=fields.Date.context_today(cls.env['dmc.audit.financial.close'])
        accounts=cls.env['account.account']
        cls.ar=accounts.create({'name':'QA AR close remediation','code':'98766221','account_type':'asset_receivable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        cls.other=accounts.create({'name':'QA other required AR','code':'98766223','account_type':'asset_receivable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        cls.counter=accounts.create({'name':'QA counter close remediation','code':'98766222','account_type':'equity','company_ids':[fields.Command.set(c.ids)]})
        cls.journal=cls.env['account.journal'].create({'name':'QA financial remediation','code':'QAFR','type':'general','company_id':c.id})
        cls.partner=cls.env['res.partner'].create({'name':'QA remediation customer'})

    def _post(self,amount):
        entry=self.env['account.move'].create({'journal_id':self.journal.id,'date':self.day,'line_ids':[
            fields.Command.create({'name':'QA AR','account_id':self.ar.id,'partner_id':self.partner.id,'date_maturity':self.day,'debit':amount}),
            fields.Command.create({'name':'QA counter','account_id':self.counter.id,'credit':amount})]})
        entry.action_post();return entry

    def _close(self,ref,amount,**kw):
        vals={'name':ref,'company_id':self.env.company.id,'category':'receivable','cutoff':self.day,'account_id':self.ar.id,
            'source_ref':ref,'source_file':base64.b64encode(b'QA only'),'source_amount':amount,'scope':'QA exact account',
            'difference_reason':'QA variance','action_owner_id':self.maker.id,'action_due':self.day+timedelta(days=1),
            'action_ref':'QA resolution'}
        vals.update(kw)
        return self.env['dmc.audit.financial.close'].with_user(self.maker).create(vals)

    def test_fingerprint_detects_offsetting_ledger_edits(self):
        first=self._post(60);second=self._post(40)
        close=self._close('QA fingerprint',100)
        close.action_submit()
        fingerprint=close.ledger_fingerprint
        self.assertTrue(fingerprint)
        # Same total and number of entries, but different source-line composition.
        for entry,new in [(first,65),(second,35)]:
            entry.button_draft()
            ar=entry.line_ids.filtered(lambda l:l.account_id==self.ar)
            counter=entry.line_ids.filtered(lambda l:l.account_id==self.counter)
            entry.write({'line_ids':[fields.Command.update(ar.id,{'debit':new}),
                                     fields.Command.update(counter.id,{'credit':new})]})
            entry.action_post()
        vals=close._ledger()
        self.assertEqual(vals['ledger_amount'],close.ledger_amount)
        self.assertEqual(vals['population'],close.population)
        self.assertNotEqual(vals['ledger_fingerprint'],fingerprint)
        with self.assertRaises(ValidationError):close.with_user(self.approver).action_approve()

    def test_remediation_and_required_account_coverage(self):
        self._post(100)
        model=self.env['dmc.audit.financial.close']
        original=self._close('QA difference',80)
        original.action_submit();original.with_user(self.approver).action_approve()
        self.assertEqual(original.match_state,'difference')
        with self.assertRaises(ValidationError):original.with_user(self.approver).action_close_difference()
        policy=self.env['dmc.financial.close.policy'].with_user(self.maker).create({'name':'QA close policy',
            'company_id':self.env.company.id,'effective_from':self.day,'account_ids':[fields.Command.set([self.ar.id,self.other.id])],
            'basis':'QA mandatory account roster'})
        with self.assertRaises(AccessError):policy.action_approve()
        policy.with_user(self.approver).action_approve()
        with self.assertRaises(AccessError):policy.write({'basis':'tamper'})
        retest=self._close('QA matching retest',100,retest_of_id=original.id)
        retest.action_submit();retest.with_user(self.approver).action_approve()
        wizard=self.env['dmc.financial.close.coverage'].with_user(self.maker).create({'cutoff':self.day})
        self.assertEqual((wizard.required_count,wizard.documented_count),(2,0))
        old=(original.source_amount,original.variance,original.ledger_fingerprint)
        with self.assertRaises(AccessError):original.action_close_difference()
        original.with_user(self.approver).action_close_difference()
        self.assertEqual(original.remediation_retest_id,retest)
        self.assertTrue(original.remediation_closed_at)
        self.assertEqual((original.source_amount,original.variance,original.ledger_fingerprint),old)
        self.assertEqual(original.match_state,'difference')
        wizard=self.env['dmc.financial.close.coverage'].with_user(self.maker).create({'cutoff':self.day})
        self.assertEqual((wizard.required_count,wizard.documented_count,wizard.coverage_label),(2,1,'50.0%'))
        self.assertEqual(wizard.missing_account_ids,self.other)
        with self.assertRaises(AccessError):original.write({'remediation_closed_at':False})

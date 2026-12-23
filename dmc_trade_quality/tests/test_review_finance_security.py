from datetime import timedelta
import base64
from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install','-at_install')
class TestReviewSnapshotPrivacy(TransactionCase):
    def test_finance_snapshot_roles_board_disclosure_and_zero_population(self):
        company=self.env.company
        full='base.group_user,mgmtsystem.group_mgmtsystem_manager,account.group_account_manager'
        mgmt='base.group_user,mgmtsystem.group_mgmtsystem_manager'
        maker=new_test_user(self.env,login='qa_review_private_maker_112',groups=full,company_id=company.id)
        approver=new_test_user(self.env,login='qa_review_private_approve_112',groups=full,company_id=company.id)
        ordinary=new_test_user(self.env,login='qa_review_private_ordinary_112',groups=mgmt,company_id=company.id)
        board=new_test_user(self.env,login='qa_review_private_board_112',groups=mgmt,company_id=company.id)
        day=fields.Date.context_today(self.env['mgmtsystem.review'])
        last=day.replace(day=1)-timedelta(days=1)
        first=last.replace(day=1)
        accounts=self.env['account.account']
        income=accounts.create({'name':'QA sensitive review income','code':'98766121','account_type':'income','company_ids':[fields.Command.set(company.ids)]})
        counter=accounts.create({'name':'QA review retained counter','code':'98766122','account_type':'equity','company_ids':[fields.Command.set(company.ids)]})
        journal=self.env['account.journal'].create({'name':'QA private review journal','code':'QAPR','type':'general','company_id':company.id})
        posted=self.env['account.move'].create({'journal_id':journal.id,'date':last,'line_ids':[
            fields.Command.create({'name':'QA income','account_id':income.id,'credit':1234.56}),
            fields.Command.create({'name':'QA counter','account_id':counter.id,'debit':1234.56})]})
        posted.action_post()
        reviews=self.env['mgmtsystem.review']
        review=reviews.with_user(maker).create({'name':'QA confidential review','date':fields.Datetime.now(),'company_id':company.id,
            'dmc_managed':True,'dmc_period_from':first,'dmc_period_to':last,'dmc_reviewer_id':approver.id,
            'user_ids':[fields.Command.set([maker.id,approver.id])],'dmc_input_notes':'QA only',
            'dmc_board_ref':'QA minutes','dmc_board_file':base64.b64encode(b'QA only'),'conclusion':'QA conclusion',
            'dmc_board_reader_ids':[fields.Command.set(board.ids)],'dmc_board_disclosure_ref':'QA explicit disclosure'})
        review.write(dict({name:'QA synthetic evidence only' for name in review._structured_inputs},dmc_unscheduled_reason='QA isolated unscheduled scenario'))
        review.action_dmc_snapshot()
        Snap=self.env['dmc.grc.review.kpi']
        domain=[('review_id','=',review.id),('code','=','FIN01')]
        owned=Snap.with_user(maker).search(domain)
        self.assertTrue(owned and owned.numeric_valid)
        self.assertAlmostEqual(owned.numeric_value,1234.56)
        self.assertFalse(Snap.with_user(ordinary).search(domain))
        self.assertFalse(Snap.with_user(board).search(domain))  # explicit reader still has no draft disclosure.
        self.assertFalse(review.with_user(ordinary).report_visible_snapshots().filtered(lambda x:x.code=='FIN01'))
        line=self.env['mgmtsystem.review.line'].with_user(maker).create({'name':'QA decision','review_id':review.id,
            'company_id':company.id,'decision':'QA no action','dmc_decision_kind':'no_action'})
        review.action_dmc_submit()
        review.with_user(approver).button_close()
        self.assertFalse(Snap.with_user(ordinary).search(domain))
        self.assertEqual(Snap.with_user(board).search(domain).ids,owned.ids)
        self.assertIn(owned.id,review.with_user(board).report_visible_snapshots().ids)
        graph=self.env['dmc.grc.kpi.trend'].with_user(ordinary).create({'company_id':company.id,
            'definition_id':self.env.ref('dmc_trade_quality.kpi_ctl03').id,'date_from':first,'date_to':last})
        with self.assertRaises(AccessError):graph.action_graph()
        # No audit reports issued in this isolated past month: zero population is not data.
        empty=Snap.search([('review_id','=',review.id),('code','=','GRC02')])
        self.assertEqual(empty.sample,0)
        self.assertFalse(empty.numeric_valid)
        self.assertEqual(empty.value,'—')
        trend=self.env['dmc.grc.kpi.trend'].with_user(approver).create({'company_id':company.id,
            'definition_id':self.env.ref('dmc_trade_quality.kpi_grc02').id,'date_from':first,'date_to':last})
        self.assertNotIn(empty.id,trend.action_graph()['domain'][0][2])

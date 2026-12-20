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
        import base64
        evidence=base64.b64encode(b"QA synthetic board evidence")
        charter=cls.env['dmc.audit.charter'].create({'name':'QA charter','company_id':c.id,'version':'QA1','mandate':'QA mandate','reporting':'QA audit committee','authority':'QA access and confidentiality','resources':'QA resources','board_ref':'QA decision','board_evidence':evidence})
        charter.with_user(cls.reviewer).action_approve()
        risk=cls.env['dmc.audit.risk'].create({'name':'QA risk','company_id':c.id,'process_id':cls.process.id,'risk_event':'QA','owner_id':cls.auditee.id,'appetite':'QA','inherent_likelihood':4,'inherent_impact':5,'residual_likelihood':4,'residual_impact':5,'response':'accept','response_plan':'QA','review_due':today+timedelta(days=30)})
        risk.with_user(cls.reviewer).action_approve()
        cls.program.write({'dmc_charter_id':charter.id,'dmc_risk_ids':[fields.Command.set(risk.ids)],'dmc_board_plan_ref':'QA board decision','dmc_board_plan_evidence':evidence,'dmc_resource_plan':'QA resources','dmc_independence':'QA independence declaration'})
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
        self.assertEqual(self.env['dmc.audit.process'].search_count([]),26)
        self.assertEqual(self.env['dmc.audit.control'].search_count([]),177)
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
    def _finance_engagement(self):
        today=fields.Date.context_today(self.env['dmc.audit.program'])
        c=self.env.company
        auditor=new_test_user(self.env,login='dmc_financial_auditor',groups='base.group_user,mgmtsystem.group_mgmtsystem_auditor,account.group_account_readonly,purchase.group_purchase_manager,sales_team.group_sale_manager,stock.group_stock_user',company_id=c.id)
        process=self.env.ref('dmc_trade_quality.audit_process_fcm')
        risk=self.env['dmc.audit.risk'].create({'name':'QA financial risk','company_id':c.id,'process_id':process.id,'risk_event':'QA','owner_id':self.auditee.id,'appetite':'QA','inherent_likelihood':4,'inherent_impact':5,'residual_likelihood':4,'residual_impact':5,'response':'accept','response_plan':'QA','review_due':today+timedelta(days=30)})
        risk.with_user(self.reviewer).action_approve()
        p=self.env['dmc.audit.program'].create({'name':'QA financial programme','company_id':c.id,'date_from':today,'date_to':today+timedelta(days=30),'objective':'QA','risk_basis':'QA','exclusions':'QA','dmc_charter_id':self.program.dmc_charter_id.id,'dmc_risk_ids':[fields.Command.set(risk.ids)],'dmc_board_plan_ref':'QA decision','dmc_board_plan_evidence':self.program.dmc_board_plan_evidence,'dmc_resource_plan':'QA hours','dmc_independence':'QA no conflict'})
        a=self.env['mgmtsystem.audit'].create({'name':'QA financial engagement','company_id':c.id,'dmc_program_id':p.id,'dmc_process_id':process.id,'date':fields.Datetime.now(),'dmc_planned_end':today+timedelta(days=10),'user_id':self.reviewer.id,'auditor_user_ids':[fields.Command.set(auditor.ids)],'auditee_user_ids':[fields.Command.set(self.auditee.ids)],'dmc_reviewer_id':self.reviewer.id,'dmc_objective':'QA financial','dmc_scope':'QA test sample','dmc_criteria':'QA approved','dmc_likelihood':4,'dmc_impact':5})
        a.action_dmc_load();p.with_user(self.reviewer).action_approve()
        a=a.with_user(auditor);a.action_dmc_start()
        return a,today

    def test_07_activity_profiles_and_governance(self):
        c=self.env.company
        c.write({'dmc_sector_trading':True,'dmc_sector_construction':True,'dmc_sector_assets':True,'dmc_sector_manufacturing':True})
        self.assertEqual(set(c.dmc_active_sectors()),{'common','trading','construction','assets','manufacturing'})
        settings=self.env['res.config.settings'].create({'company_id':c.id})
        self.assertTrue(settings.dmc_sector_manufacturing)
        settings.write({'dmc_sector_manufacturing':False})
        self.assertFalse(c.dmc_sector_manufacturing)
        with self.assertRaises(AccessError): self.program.dmc_charter_id.write({'mandate':'tampered'})
        with self.assertRaises(AccessError): self.program.dmc_risk_ids.write({'residual_impact':1})
        self.assertEqual(len(self.env['dmc.audit.control'].search([('dmc_analysis_rule','!=',False)])),15)

    def test_08_source_analytics_and_read_only(self):
        a,today=self._finance_engagement()
        c=self.env.company
        ac=self.env['account.account']
        debit=ac.create({'name':'QA debit','code':'997991','account_type':'asset_current','company_ids':[fields.Command.set(c.ids)]})
        credit=ac.create({'name':'QA credit','code':'997992','account_type':'equity','company_ids':[fields.Command.set(c.ids)]})
        j=self.env['account.journal'].create({'name':'QA Journal control','code':'QAF1','type':'general','company_id':c.id})
        entry=self.env['account.move'].create({'journal_id':j.id,'date':today,'company_id':c.id,'line_ids':[fields.Command.create({'name':'QA debit','account_id':debit.id,'debit':100}),fields.Command.create({'name':'QA credit','account_id':credit.id,'credit':100})]})
        entry.action_post()
        line=a.line_ids.filtered(lambda l:l.dmc_analysis_rule=='journal_reference')
        line.write({'dmc_analysis_from':today,'dmc_analysis_to':today})
        line.action_dmc_run_analysis()
        result=line.dmc_analysis_ids[0]
        self.assertTrue(result.population>=1)
        self.assertIn(entry.id,result.line_ids.mapped('record_id'))
        self.assertEqual(result.analysis_status,'signals')
        before=entry.amount_total
        with self.assertRaises(AccessError):result.write({'exception_count':0})
        with self.assertRaises(AccessError):result.line_ids[0].write({'signal':'tampered'})
        self.assertEqual(entry.amount_total,before)
        line.write({'dmc_result':'pass','comments':'QA investigation'})
        with self.assertRaises(ValidationError):line._dmc_validate_result()
        line.write({'dmc_exception_disposition':'QA explanation'})
        line._dmc_validate_result()
        balanced=a.line_ids.filtered(lambda l:l.dmc_analysis_rule=='journal_balance')
        balanced.write({'dmc_analysis_from':today,'dmc_analysis_to':today})
        balanced.action_dmc_run_analysis()
        self.assertEqual(balanced.dmc_analysis_ids[0].exception_count,0)
        self.assertEqual(balanced.dmc_analysis_ids[0].analysis_status,'clean')
        # Execute all common rules against actual database data to verify native models/fields.
        for rule in a.line_ids.filtered(lambda l:l.dmc_analysis_rule and l.dmc_analysis_rule not in ('journal_reference','journal_balance')):
            rule.write({'dmc_analysis_from':today,'dmc_analysis_to':today})
            rule.action_dmc_run_analysis()
            self.assertTrue(rule.dmc_analysis_ids)
        self.assertFalse(self.env['dmc.audit.analysis'].with_user(self.outsider).search([('audit_id','=',a.id)]))

    def test_09_three_way_match_receipt_shortage(self):
        a,today=self._finance_engagement()
        c=self.env.company
        ac=self.env['account.account']
        payable=ac.create({'name':'QA payable','code':'997981','account_type':'liability_payable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        expense=ac.create({'name':'QA cost','code':'997982','account_type':'expense_direct_cost','company_ids':[fields.Command.set(c.ids)]})
        vendor=self.env['res.partner'].create({'name':'QA vendor three way','property_account_payable_id':payable.id})
        journal=self.env['account.journal'].create({'name':'QA Vendor Bills','code':'QAF2','type':'purchase','company_id':c.id,'default_account_id':expense.id})
        product=self.env['product.product'].create({'name':'QA steel ton','is_storable':True,'purchase_ok':True,'dmc_trade_material':'steel','uom_id':self.env.ref('uom.product_uom_kgm').id})
        po=self.env['purchase.order'].create({'partner_id':vendor.id,'company_id':c.id,'order_line':[fields.Command.create({'product_id':product.id,'name':'QA steel 10000 kg','product_qty':10000,'product_uom_id':product.uom_id.id,'price_unit':1,'date_planned':fields.Datetime.now()})]})
        po.button_confirm()
        pick=po.picking_ids[0]
        moves=pick.move_ids
        moves.quantity=9800
        moves.picked=True
        pick.with_context(skip_backorder=True,cancel_backorder=True).button_validate()
        self.assertEqual(pick.state,'done')
        self.assertAlmostEqual(po.order_line.qty_received,9800)
        bill=self.env['account.move'].create({'move_type':'in_invoice','journal_id':journal.id,'company_id':c.id,'partner_id':vendor.id,'invoice_date':today,'date':today,'ref':'QA-3WAY-001','invoice_line_ids':[fields.Command.create({'name':'QA steel 10000 kg','account_id':expense.id,'purchase_line_id':po.order_line.id,'product_id':product.id,'product_uom_id':product.uom_id.id,'quantity':10000,'price_unit':1,'tax_ids':[fields.Command.clear()]})]})
        bill.action_post()
        line=a.line_ids.filtered(lambda l:l.dmc_analysis_rule=='bill_vs_receipt')
        line.write({'dmc_analysis_from':today,'dmc_analysis_to':today})
        line.action_dmc_run_analysis()
        run=line.dmc_analysis_ids[0]
        self.assertIn(po.order_line.id,run.line_ids.mapped('record_id'))
        self.assertTrue(any('10000.000' in l.signal and '9800.000' in l.signal for l in run.line_ids))
        self.assertEqual(bill.state,'posted')
        self.assertAlmostEqual(po.order_line.qty_received,9800)
    def test_10_review_snapshot_and_governance_metrics(self):
        import base64
        a=self._start();self._results(a);a.action_dmc_submit();a.with_user(self.reviewer).button_close()
        today=fields.Date.context_today(self.env['mgmtsystem.review'])
        c=self.env.company
        chair=new_test_user(self.env,login='dmc_review_chair',groups='base.group_user,mgmtsystem.group_mgmtsystem_manager',company_id=c.id)
        review=self.env['mgmtsystem.review'].create({'name':'QA management review','date':fields.Datetime.now(),'company_id':c.id,'dmc_managed':True,'dmc_period_from':today.replace(day=1),'dmc_period_to':today,'dmc_reviewer_id':chair.id,'user_ids':[fields.Command.set([chair.id,self.env.uid])],'dmc_audit_ids':[fields.Command.set(a.ids)],'dmc_risk_ids':[fields.Command.set(self.program.dmc_risk_ids.ids)],'dmc_input_notes':'QA actual inputs','dmc_board_ref':'QA minutes','dmc_board_file':base64.b64encode(b'QA only, no real governance approval'),'conclusion':'QA conclusion'})
        review.action_dmc_snapshot()
        self.assertEqual(len(review.dmc_snapshot_ids),64)
        result=review.dmc_snapshot_ids.filtered(lambda l:l.code=='GRC02')
        self.assertEqual(result.value,'1.00')
        self.assertEqual(result.status,'محتسب')
        with self.assertRaises(AccessError):result.write({'value':'99.0'})
        with self.assertRaises(ValidationError):review.action_dmc_submit()
        review.line_ids.create({'name':'QA decision','review_id':review.id,'company_id':c.id,'decision':'QA documented no further action','dmc_decision_kind':'no_action'})
        review.action_dmc_submit()
        with self.assertRaises(AccessError):review.button_close()
        review.with_user(chair).button_close()
        self.assertEqual(review.state,'done')
        self.assertEqual(review.dmc_stage,'issued')
        with self.assertRaises(AccessError):review.line_ids.write({'decision':'tampered'})
        from ..models.performance import MetricEngine
        wizard=self.env['dmc.trade.kpi.review'].create({'company_id':c.id,'date_from':today.replace(day=1),'date_to':today})
        self.assertEqual(MetricEngine(wizard).compute('GRC11'),(1,1))

    def test_11_risk_reassessment_supersedes(self):
        old=self.program.dmc_risk_ids
        action=old.with_user(self.reviewer).action_revision()
        new=self.env['dmc.audit.risk'].browse(action['res_id'])
        self.assertEqual(new.supersedes_id,old)
        new.with_user(self.reviewer).action_approve()
        self.assertEqual(old.state,'closed')
        self.assertEqual(new.state,'approved')

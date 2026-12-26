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
        cls.program.write({'dmc_staff_hours':100,'dmc_budget_ref':'QA approved zero external expense','dmc_competency_ref':'QA team skills','dmc_competency_evidence':evidence})
        cls.audit.write({'dmc_planned_hours':20,'dmc_independence_ref':'QA team independence','dmc_conflict_check':'clear'})
        cls.audit.action_dmc_load()
    def _start(self):
        self.program.with_user(self.reviewer).action_approve()
        audit=self.audit.with_user(self.auditor)
        audit.action_dmc_start()
        return audit
    def _results(self,a):
        a.line_ids.write({'dmc_result':'pass','comments':'QA test actual outcome','dmc_population':10,'dmc_sample':3,'dmc_evidence_ref':'QA workpaper','dmc_population_ref':'QA source','dmc_sample_method':'judgment','dmc_sample_refs':'QA items 1,2,3'})
        a.line_ids.filtered(lambda l:l.dmc_analysis_rule).write({'dmc_result':'na','comments':'QA scenario excludes targeted native analytic test; separate test covers analytical methods','dmc_evidence_ref':'QA documented test scope'})
        a.write({'dmc_summary':'QA conclusion, limited scope','dmc_actual_hours':18,'dmc_hours_evidence':'QA time record'})
    def test_01_catalog_and_plan(self):
        self.assertEqual(self.env['dmc.audit.process'].search_count([]),26)
        self.assertEqual(self.env['dmc.audit.control'].search_count([]),235)
        self.assertEqual(len(self.audit.line_ids),9)
        self.assertEqual(self.audit.dmc_risk_score,20)
        self.assertEqual(self.audit.dmc_risk_level,'critical')
        with self.assertRaises(AccessError):self.program.action_approve()
        with self.assertRaises(ValidationError):self.audit.with_user(self.auditor).action_dmc_start()
        with self.assertRaises(ValidationError):self.audit.action_dmc_load()
    def _add_catalog_control(self, suffix):
        return self.env['dmc.audit.control'].create({'process_id':self.process.id,
            'code':'QA-SYNC-'+suffix,'name':'QA control added after initial load',
            'expectation':'QA approved criterion','evidence':'QA evidence testing',
            'reference':'QA synthetic control'})
    def test_catalog_update_preserves_draft_lines_and_approved_scope(self):
        old=self.audit.line_ids
        first=self._add_catalog_control('DRAFT')
        self.assertTrue(self.audit.dmc_catalog_sync_needed)
        with self.assertRaises(ValidationError):
            self.program.with_user(self.reviewer).action_approve()
        self.audit.action_dmc_load()
        self.assertEqual(self.audit.line_ids-old,self.audit.line_ids.filtered(lambda l:l.dmc_control_id==first))
        self.assertEqual(old,self.audit.line_ids & old)
        self.assertFalse(self.audit.dmc_catalog_sync_needed)
        self.program.with_user(self.reviewer).action_approve()
        frozen=self.audit.line_ids
        second=self._add_catalog_control('AFTER-APPROVAL')
        self.assertFalse(self.audit.dmc_catalog_sync_needed)
        with self.assertRaises(ValidationError):
            self.audit.action_dmc_load()
        self.audit.with_user(self.auditor).action_dmc_start()
        self.assertEqual(self.audit.line_ids,frozen)
        self.assertNotIn(second,self.audit.line_ids.dmc_control_id)
        self.assertEqual(self.audit.dmc_stage,'fieldwork')
    def test_department_catalog_hr_and_sector_coverage(self):
        new=self.env['dmc.audit.control'].search([('code','in',[
            'HRM-%02d'%n for n in range(7,27)])])
        self.assertEqual(len(new),20)
        self.assertEqual(new.process_id,self.env.ref('dmc_trade_quality.audit_process_hrm'))
        self.assertTrue(all(c.dmc_risk_statement and c.dmc_control_design and c.dmc_assertion
                            and c.dmc_frequency and c.evidence and 'ISO 30414:2025' in c.reference
                            for c in new))
        self.assertFalse(new.filtered('dmc_analysis_rule'))
        refs=self.env['ir.model.data'].search([('module','=','dmc_trade_quality'),
            ('name','=like','audit_control_department_v112_%')])
        self.assertEqual(len(refs),48)
        self.assertEqual(len(self.env['dmc.audit.control'].browse(refs.mapped('res_id')).process_id),26)
    def test_controlled_audit_conversion_guards_effective_state(self):
        model=self.env['mgmtsystem.audit']
        legacy=model.create({'name':'QA legacy conversion','date':fields.Datetime.now(),'company_id':self.env.company.id})
        with self.assertRaises(AccessError):legacy.write({'dmc_process_id':self.process.id,'dmc_stage':'issued','state':'done'})
        self.assertFalse(legacy.dmc_process_id)
        self.assertEqual(legacy.state,'open')
        with self.assertRaises(AccessError):model.with_context(default_dmc_process_id=self.process.id,default_dmc_stage='issued').create({'name':'QA default injection'})
        legacy.write({'dmc_process_id':self.process.id,'dmc_program_id':self.program.id,'dmc_objective':'QA normal conversion'})
        self.assertEqual(legacy.dmc_stage,'plan')
        with self.assertRaises(AccessError):legacy.write({'dmc_process_id':False})
        with self.assertRaises(AccessError):legacy.button_close()
        standalone=model.create({'name':'QA ordinary legacy','date':fields.Datetime.now()})
        standalone.button_close()
        self.assertEqual(standalone.state,'done')
        with self.assertRaises(AccessError):standalone.write({'dmc_process_id':self.process.id})

    def test_verification_line_effective_parent_protection(self):
        audit=self._start();self._results(audit);audit.action_dmc_submit()
        original=audit.line_ids
        line_model=self.env['mgmtsystem.verification.line']
        with self.assertRaises(AccessError):line_model.with_context(default_audit_id=audit.id).create({'name':'QA hidden control injection'})
        legacy=self.env['mgmtsystem.audit'].create({'name':'QA normal legacy parent'})
        line=line_model.create({'name':'QA legacy verification','audit_id':legacy.id})
        with self.assertRaises(AccessError):line.write({'audit_id':audit.id})
        self.assertEqual(audit.line_ids,original)
        self.assertEqual(line.audit_id,legacy)

    def test_resource_plan_bounds_and_sample_provenance(self):
        self.program.write({'dmc_staff_hours':1})
        with self.assertRaises(ValidationError): self.program.with_user(self.reviewer).action_approve()
        self.program.write({'dmc_staff_hours':100})
        a=self._start();self._results(a)
        manual=a.line_ids.filtered(lambda l:not l.dmc_analysis_rule)[:1]
        manual.write({'dmc_population_ref':False})
        with self.assertRaises(ValidationError):a.action_dmc_submit()
        manual.write({'dmc_population_ref':'QA source'})
        a.action_dmc_submit();self.assertEqual(a.dmc_stage,'review')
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
    def test_audit_finding_provenance_and_confidentiality(self):
        a=self._start(); self._results(a)
        lm=self.env['mgmtsystem.verification.line']
        self.assertFalse(lm.with_user(self.auditee).search([('audit_id','=',a.id)]))
        self.assertTrue(lm.with_user(self.reviewer).search([('audit_id','=',a.id)]))
        nc=self.env['mgmtsystem.nonconformity'].with_user(self.auditee)
        vals={'name':'QA provenance','description':'QA ordinary NC','company_id':a.company_id.id,'partner_id':a.company_id.partner_id.id,'responsible_user_id':self.auditee.id,'manager_user_id':self.reviewer.id}
        with self.assertRaises(AccessError): nc.create(dict(vals,dmc_audit_due_date=fields.Date.today(),dmc_audit_severity='high'))
        with self.assertRaises(AccessError): nc.with_context(default_dmc_audit_due_date=fields.Date.today()).create(vals)
        ordinary=nc.create(vals); self.assertFalse(ordinary.dmc_audit_due_date)
        line=a.line_ids[0]
        line.write({'dmc_result':'fail','comments':'QA variance','dmc_cause':'QA cause','dmc_effect':'QA impact','dmc_recommendation':'QA reconcile','dmc_severity':'high','dmc_owner_id':self.auditee.id,'dmc_due_date':fields.Date.today()+timedelta(days=10)})
        line.action_dmc_finding(); f=line.dmc_finding_id
        self.assertTrue(f); self.assertEqual(f.state,'draft')
        with self.assertRaises(AccessError): f.with_context(is_writing=True,dmc_audit_close_token='spoof').write({'closing_date':fields.Datetime.now()})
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
        self.assertIn('dir="rtl"',html.decode())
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
        p.write({'dmc_staff_hours':100,'dmc_budget_ref':'QA approved zero external expense','dmc_competency_ref':'QA team skills','dmc_competency_evidence':self.program.dmc_board_plan_evidence})
        a.write({'dmc_planned_hours':20,'dmc_independence_ref':'QA team independence','dmc_conflict_check':'clear'})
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
        self.assertEqual(len(self.env['dmc.audit.control'].search([('dmc_analysis_rule','!=',False)])),25)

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
        review.write(dict({name:"QA synthetic evidence only" for name in review._structured_inputs},dmc_unscheduled_reason="QA unscheduled test"))
        review.action_dmc_snapshot()
        self.assertEqual(len(review.dmc_snapshot_ids),154)
        snapshot_codes = review.dmc_snapshot_ids.mapped('code')
        self.assertEqual(len(set(snapshot_codes)),154)
        self.assertEqual(set(snapshot_codes),set(self.env['dmc.trade.kpi.definition'].search([]).mapped('code')))
        self.assertTrue({f'QMS{i:02d}' for i in range(1,7)} | {f'CTL{i:02d}' for i in range(1,7)} <= set(snapshot_codes))
        result=review.dmc_snapshot_ids.filtered(lambda l:l.code=='GRC02')
        self.assertEqual(result.value,'1.00')
        self.assertEqual(result.status,'محتسب')
        with self.assertRaises(AccessError):result.write({'value':'99.0'})
        with self.assertRaises(ValidationError):review.action_dmc_submit()
        review.line_ids.create({'name':'QA decision','review_id':review.id,'company_id':c.id,'decision':'QA documented no further action','dmc_decision_kind':'no_action'})
        original=review.line_ids
        legacy=self.env['mgmtsystem.review'].create({'name':'QA legacy review','date':fields.Datetime.now(),'company_id':c.id})
        outsider=self.env['mgmtsystem.review.line'].create({'name':'QA external decision','review_id':legacy.id,'company_id':c.id,'decision':'QA other decision'})
        # Drafts remain editable, but cannot acquire a decision through reparenting.
        original.write({'decision':'QA revised draft decision'})
        with self.assertRaises(AccessError):outsider.write({'review_id':review.id})
        other_company=self.env['res.company'].create({'name':'QA review second company'})
        with self.assertRaises(AccessError):original.write({'company_id':other_company.id})
        review.action_dmc_submit()
        with self.assertRaises(AccessError):outsider.write({'review_id':review.id})
        with self.assertRaises(AccessError):original.unlink()
        with self.assertRaises(AccessError):review.button_close()
        review.with_user(chair).button_close()
        self.assertEqual(review.state,'done')
        self.assertEqual(review.dmc_stage,'issued')
        approval=(review.dmc_approved_by.id,review.dmc_approved_at)
        report=self.env['ir.actions.report']
        def render():
            content,fmt=report._render_qweb_html('dmc_trade_quality.report_performance_review',[review.id])
            self.assertEqual(fmt,'html')
            return content.decode()
        before=render()
        self.assertIn('QA revised draft decision',before)
        self.assertNotIn('QA external decision',before)
        with self.assertRaises(AccessError):review.line_ids.write({'decision':'tampered'})
        with self.assertRaises(AccessError):outsider.write({'review_id':review.id})
        with self.assertRaises(AccessError):original.unlink()
        with self.assertRaises(AccessError):review.unlink()
        with self.assertRaises(AccessError):self.env['mgmtsystem.review.line'].create({'name':'QA forbidden decision','review_id':review.id})
        with self.assertRaises(AccessError):self.env['mgmtsystem.review.line'].with_context(default_review_id=review.id).create({'name':'QA context injection'})
        with self.assertRaises(AccessError):review.write({'line_ids':[fields.Command.link(outsider.id)]})
        self.assertEqual(review.line_ids,original)
        self.assertEqual((review.dmc_approved_by.id,review.dmc_approved_at),approval)
        after=render()
        self.assertIn('QA revised draft decision',after)
        self.assertNotIn('QA external decision',after)
        self.assertNotIn('tampered',after)
        from ..models.performance import MetricEngine
        wizard=self.env['dmc.trade.kpi.review'].create({'company_id':c.id,'date_from':today.replace(day=1),'date_to':today})
        self.assertEqual(MetricEngine(wizard).compute('GRC11'),(1,1))

    def test_11_risk_reassessment_supersedes(self):
        old=self.program.dmc_risk_ids
        action=old.with_user(self.reviewer).action_revision()
        new=self.env['dmc.audit.risk'].browse(action['res_id'])
        self.assertEqual(new.supersedes_id,old)
        with self.assertRaises(AccessError):new.with_user(self.reviewer).action_approve()
        new.action_approve()
        self.assertEqual(old.state,'closed')
        self.assertEqual(new.state,'approved')

    def test_12_risk_ranked_plan_repeat_safe(self):
        from datetime import timedelta
        p=self.program
        # Existing inventory engagement remains intact; a second approved risk creates one additional draft.
        process=self.env.ref('dmc_trade_quality.audit_process_gov')
        old=p.dmc_risk_ids[0]
        risk=self.env['dmc.audit.risk'].create({'name':'QA governance risk','company_id':p.company_id.id,'process_id':process.id,'risk_event':'QA','owner_id':self.auditee.id,'appetite':'QA','inherent_likelihood':5,'inherent_impact':5,'residual_likelihood':5,'residual_impact':5,'response':'accept','response_plan':'QA action','review_due':fields.Date.today()+timedelta(days=20)})
        risk.with_user(self.reviewer).action_approve()
        p.write({'dmc_risk_ids':[fields.Command.set((old|risk).ids)],'dmc_plan_auditor_ids':[fields.Command.set(self.auditor.ids)],'dmc_plan_reviewer_id':self.reviewer.id,'dmc_plan_days':3,'dmc_plan_risk_min':12})
        p.action_dmc_propose_plan()
        self.assertEqual(len(p.engagement_ids),2)
        new=p.engagement_ids.filtered(lambda a:a.dmc_process_id==process)
        self.assertEqual(new.dmc_risk_score,25)
        self.assertTrue(new.line_ids)
        self.assertEqual(new.dmc_stage,'plan')
        p.action_dmc_propose_plan()
        self.assertEqual(len(p.engagement_ids),2)

    def test_13_followup_escalation_and_no_duplicates(self):
        from datetime import timedelta
        risk=self.env['dmc.audit.risk'].create({'name':'QA overdue risk','company_id':self.env.company.id,'process_id':self.process.id,'risk_event':'QA','owner_id':self.auditee.id,'appetite':'QA','inherent_likelihood':4,'inherent_impact':5,'residual_likelihood':4,'residual_impact':5,'response':'accept','response_plan':'QA action','review_due':fields.Date.today()-timedelta(days=35)})
        risk.with_user(self.reviewer).action_approve()
        m=self.env['dmc.audit.followup.signal'].with_user(self.reviewer)
        m._refresh(self.env.company)
        sig=m.search([('kind','=','risk'),('source_id','=',risk.id)])
        self.assertEqual(len(sig),1)
        self.assertEqual(sig.escalation,'critical')
        self.assertEqual(sig.state,'open')
        m._refresh(self.env.company)
        self.assertEqual(m.search_count([('kind','=','risk'),('source_id','=',risk.id)]),1)
        act=risk.with_user(self.reviewer).action_revision()
        revised=self.env['dmc.audit.risk'].browse(act['res_id'])
        revised.write({'review_due':fields.Date.today()+timedelta(days=30)})
        with self.assertRaises(AccessError):revised.with_user(self.reviewer).action_approve()
        revised.action_approve()
        m._refresh(self.env.company)
        self.assertEqual(sig.state,'resolved')

    def test_14_trend_uses_issued_complete_period_and_latest_snapshot(self):
        import base64
        today=fields.Date.context_today(self.env['mgmtsystem.review'])
        last=today.replace(day=1)-timedelta(days=1)
        first=last.replace(day=1)
        c=self.env.company
        chair=new_test_user(self.env,login='dmc_trend_chair',groups='base.group_user,mgmtsystem.group_mgmtsystem_manager',company_id=c.id)
        rmodel=self.env['mgmtsystem.review']
        records=rmodel.browse()
        for index in range(2):
            record=rmodel.create({'name':'QA trend '+str(index),'date':fields.Datetime.now(),'company_id':c.id,'dmc_managed':True,'dmc_period_from':first,'dmc_period_to':last,'dmc_reviewer_id':chair.id,'user_ids':[fields.Command.set([chair.id,self.env.uid])],'dmc_input_notes':'QA source','dmc_board_ref':'QA minutes','dmc_board_file':base64.b64encode(b'QA only'),'conclusion':'QA trend'})
            record.write(dict({name:"QA synthetic evidence only" for name in record._structured_inputs},dmc_unscheduled_reason="QA unscheduled test"))
            record.action_dmc_snapshot()
            record.line_ids.create({'name':'QA decision','review_id':record.id,'company_id':c.id,'decision':'QA decision no action','dmc_decision_kind':'no_action'})
            record.action_dmc_submit();record.with_user(chair).button_close()
            records|=record
        wizard=self.env['dmc.grc.kpi.trend'].create({'company_id':c.id,'definition_id':self.env.ref('dmc_trade_quality.kpi_grc02').id,'date_from':first,'date_to':last,'period_type':'month'})
        result=wizard._eligible()
        self.assertEqual(len(result),1)
        self.assertEqual(result.review_id,records[-1])
        self.assertFalse(result.numeric_valid)
        self.assertEqual(result.value,'—')
        self.assertEqual(wizard.action_graph()['domain'],[('id','in',[])])

    def test_15_arabic_report_pdf_real_renderer(self):
        # A transactional Odoo test cannot safely fetch its own uncommitted
        # report assets over HTTP. Render the actual QWeb HTML with the real
        # local PDF engine, with no network assets, and enforce a timeout.
        import shutil,subprocess,tempfile
        from pathlib import Path
        from lxml import html as lhtml
        binary=shutil.which('wkhtmltopdf')
        if not binary:self.skipTest('wkhtmltopdf is unavailable in this environment')
        a=self._start();self._results(a);a.action_dmc_submit();a.with_user(self.reviewer).button_close()
        content,fmt=self.env['ir.actions.report']._render_qweb_html('dmc_trade_quality.report_corporate_audit',[a.id])
        self.assertEqual(fmt,'html')
        tree=lhtml.fromstring(content)
        for node in tree.xpath('//link|//script|//iframe|//img[not(starts-with(@src,"data:"))]|//base'):
            if node.getparent() is not None:node.getparent().remove(node)
        encoded=lhtml.tostring(tree,encoding='UTF-8',method='html')
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'arabic_audit.html';dst=Path(tmp)/'arabic_audit.pdf'
            src.write_bytes(encoded)
            result=subprocess.run([binary,'--quiet','--encoding','UTF-8','--disable-local-file-access','--load-error-handling','ignore',str(src),str(dst)],capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-1000:])
            pdf=dst.read_bytes()
            self.assertTrue(pdf.startswith(b'%PDF'))
            self.assertGreater(len(pdf),1000)

    def test_governance_effective_initial_defaults(self):
        for name,context in [
            ('dmc.audit.program',{'default_state':'approved'}),
            ('dmc.audit.program',{'default_prepared_by':self.auditee.id}),
            ('dmc.audit.charter',{'default_state':'approved'}),
            ('dmc.audit.charter',{'default_prepared_by':self.auditee.id}),
            ('dmc.audit.risk',{'default_state':'approved'}),
            ('dmc.audit.risk',{'default_approved_by':self.reviewer.id}),
            ('dmc.audit.risk',{'default_create_uid':self.auditee.id}),
        ]:
            with self.subTest(model=name,context=context):
                with self.assertRaises(AccessError):
                    self.env[name].with_context(**context).create({})
        risk=self.program.dmc_risk_ids
        original=risk.control_ids
        model=self.env['dmc.audit.risk.control']
        with self.assertRaises(AccessError):
            model.with_context(default_risk_id=risk.id).create({})
        self.assertEqual(risk.control_ids,original)

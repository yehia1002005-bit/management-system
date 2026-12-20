from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestTradeQuality(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.inspector = new_test_user(cls.env, login="dmc_test_inspector", groups="base.group_user,mgmtsystem.group_mgmtsystem_user,stock.group_stock_user,purchase.group_purchase_user,sales_team.group_sale_salesman", company_id=cls.env.company.id)
        cls.approver = new_test_user(cls.env, login="dmc_test_approver", groups="base.group_user,mgmtsystem.group_mgmtsystem_user_manager,stock.group_stock_manager,purchase.group_purchase_manager,sales_team.group_sale_manager", company_id=cls.env.company.id)
        cls.partner=cls.env["res.partner"].create({"name":"DMC QA supplier"})
        cls.product=cls.env["product.product"].create({"name":"DMC QA steel","is_storable":True,"dmc_trade_material":"steel"})
        cls.wh=cls.env["stock.warehouse"].search([("company_id","=",cls.env.company.id)],limit=1)
        cls.pick=cls.env["stock.picking"].with_user(cls.approver).create({"picking_type_id":cls.wh.in_type_id.id,"location_id":cls.env.ref("stock.stock_location_suppliers").id,"location_dest_id":cls.wh.lot_stock_id.id,"partner_id":cls.partner.id,"dmc_trade_quality_required":True})
        cls.move=cls.env["stock.move"].create({"picking_id":cls.pick.id,"product_id":cls.product.id,"product_uom_qty":10,"product_uom":cls.product.uom_id.id,"location_id":cls.pick.location_id.id,"location_dest_id":cls.pick.location_dest_id.id})
        cls.pick.action_confirm()
        cls.ml=cls.move.move_line_ids[:1]
        if cls.ml:
            cls.ml.quantity=10
        else:
            cls.ml=cls.env["stock.move.line"].create({"picking_id":cls.pick.id,"move_id":cls.move.id,"product_id":cls.product.id,"product_uom_id":cls.product.uom_id.id,"quantity":10,"location_id":cls.pick.location_id.id,"location_dest_id":cls.pick.location_dest_id.id})
        cls.template=cls.env.ref("dmc_trade_quality.template_steel_receipt")

    def _inspection(self, who=None):
        ins=self.env["dmc.trade.quality.inspection"].with_user(who or self.inspector).create({"company_id":self.env.company.id,"partner_id":self.partner.id,"picking_id":self.pick.id,"move_line_id":self.ml.id,"product_id":self.product.id,"material":"steel","phase":"receipt","template_id":self.template.id})
        ins.action_load_template()
        return ins

    def _submit(self,ins,fail=False):
        ins.line_ids.write({"result":"pass"})
        if fail:
            ins.line_ids[0].write({"result":"fail","note":"Defect recorded"})
        ins.action_submit()

    def test_01_template_and_missing_checks(self):
        ins=self._inspection()
        self.assertEqual(len(ins.line_ids),len(self.template.line_ids))
        with self.assertRaises(ValidationError): ins.action_submit()
        ins.line_ids[0].unlink()
        ins.line_ids.write({"result":"pass"})
        with self.assertRaises(ValidationError):ins.action_submit()

    def test_02_independent_approval_and_gate(self):
        ins=self._inspection(self.approver)
        self._submit(ins)
        with self.assertRaises(AccessError):ins.action_accept()
        with self.assertRaises(ValidationError):self.pick._dmc_check_quality_gate()
        # Another user with the approval group, not the submitting inspector.
        another=new_test_user(self.env,login="dmc_test_second_reviewer",groups="base.group_user,mgmtsystem.group_mgmtsystem_user_manager,stock.group_stock_manager,purchase.group_purchase_manager,sales_team.group_sale_manager",company_id=self.env.company.id)
        ins.with_user(another).action_accept()
        self.pick._dmc_check_quality_gate()
        self.assertEqual(ins.state,"accepted")
        self.assertEqual(ins.acceptance_score,100.0)
        with self.assertRaises(AccessError):ins.write({"actual_pieces":20})

    def test_03_reject_creates_nonconformity(self):
        ins=self._inspection()
        self._submit(ins,True)
        rev=ins.with_user(self.approver)
        with self.assertRaises(ValidationError):rev.action_accept()
        rev.write({"rejection_reason":"عدم مطابقة المواصفة"})
        rev.action_reject()
        self.assertEqual(rev.state,"rejected")
        self.assertEqual(rev.nonconformity_id.dmc_trade_inspection_id,rev)
        with self.assertRaises(ValidationError):self.pick._dmc_check_quality_gate()

    def test_04_quantity_changed_blocks_gate(self):
        ins=self._inspection()
        self._submit(ins)
        ins.with_user(self.approver).action_accept()
        self.pick._dmc_check_quality_gate()
        self.ml.quantity=9
        with self.assertRaises(ValidationError):self.pick._dmc_check_quality_gate()

    def test_05_direct_rpc_and_invalid_measurements(self):
        ins=self._inspection()
        with self.assertRaises(AccessError):ins.write({"state":"accepted"})
        with self.assertRaises(ValidationError):ins.write({"actual_net_kg":-1})
        with self.assertRaises(AccessError):self.pick.with_user(self.inspector).write({"dmc_trade_quality_required":False})

    def test_06_latest_rejection_blocks_previous_acceptance(self):
        first=self._inspection()
        self._submit(first)
        first.with_user(self.approver).action_accept()
        self.pick._dmc_check_quality_gate()
        second=self._inspection()
        self._submit(second,True)
        reviewer=second.with_user(self.approver)
        reviewer.write({"rejection_reason":"اختلاف لاحق"})
        reviewer.action_reject()
        with self.assertRaises(ValidationError):self.pick._dmc_check_quality_gate()

    def test_07_kpi_catalog_and_no_fictitious_results(self):
        catalog=self.env["dmc.trade.kpi.definition"].search([])
        self.assertEqual(len(catalog),64)
        self.assertEqual(len(catalog.filtered(lambda x:x.basis=="verified")),14)
        review=self.env["dmc.trade.kpi.review"].with_user(self.inspector).create({})
        review.action_calculate()
        self.assertEqual(len(review.line_ids),64)
        fin=review.line_ids.filtered(lambda l:l.area=="finance")
        self.assertTrue(fin and all(l.status=="restricted" for l in fin))
        self.assertTrue(all(l.value_display=="—" for l in fin))

    def test_08_kpi_source_calculation_and_target(self):
        from ..models.performance import MetricEngine
        review=self.env["dmc.trade.kpi.review"].create({})
        n=self.env["stock.picking"].search_count([("company_id","=",self.env.company.id),("picking_type_code","=","internal"),("state","=","done"),("date_done",">=",MetricEngine(review).start),("date_done","<",MetricEngine(review).end)])
        self.assertEqual(MetricEngine(review).compute("INV02"),(n,n))
        self.assertIsNone(MetricEngine(review).compute("PUR05"))
        self.assertEqual(MetricEngine(review).compute("FIN01"),None) if not self.env["account.move.line"].search_count([("company_id","=",self.env.company.id),("date",">=",review.date_from),("date","<=",review.date_to),("parent_state","=","posted"),("account_id.account_type","=","income")]) else None

    def _evidence_users(self):
        groups="base.group_user,stock.group_stock_manager,account.group_account_manager,mgmtsystem.group_mgmtsystem_user"
        maker=new_test_user(self.env,login="dmc_evidence_maker",groups=groups,company_id=self.env.company.id)
        reviewer=new_test_user(self.env,login="dmc_evidence_reviewer",groups=groups+",mgmtsystem.group_mgmtsystem_user_manager",company_id=self.env.company.id)
        return maker,reviewer

    def _evidence_values(self,code="INV04",**kwargs):
        import base64
        today=fields.Date.context_today(self.env["dmc.trade.kpi.evidence"])
        vals=dict(company_id=self.env.company.id,definition_id=self.env.ref("dmc_trade_quality.kpi_"+code.lower()).id,
            date_from=today.replace(day=1),date_to=today,numerator=9,denominator=10,sample_count=10,
            source_reference="QA source report",policy_note="QA baseline with documented scope",evidence_file=base64.b64encode(b"Test only, not operational evidence"))
        vals.update(kwargs)
        return vals

    def test_09_approved_source_review_and_numeric_value(self):
        maker,reviewer=self._evidence_users()
        evidence=self.env["dmc.trade.kpi.evidence"].with_user(maker).create(self._evidence_values())
        review=self.env["dmc.trade.kpi.review"].with_user(maker).create({})
        review.action_calculate()
        initial=review.line_ids.filtered(lambda x:x.code=="INV04")
        self.assertEqual(initial.status,"blocked")
        evidence.action_submit()
        with self.assertRaises(AccessError):evidence.action_approve()
        with self.assertRaises(AccessError):evidence.write({"numerator":10})
        evidence.with_user(reviewer).action_approve()
        self.assertEqual(evidence.result,90)
        review.action_calculate()
        line=review.line_ids.filtered(lambda x:x.code=="INV04")
        self.assertEqual(line.status,"verified")
        self.assertEqual(line.value,90)
        self.assertEqual(line.sample_count,10)
        with self.assertRaises(AccessError):evidence.write({"state":"draft"})

    def test_10_evidence_quality_and_sensitive_access(self):
        maker,reviewer=self._evidence_users()
        evidence=self.env["dmc.trade.kpi.evidence"].with_user(maker).create(self._evidence_values(numerator=11))
        with self.assertRaises(ValidationError):evidence.action_submit()
        evidence.write({"numerator":9,"denominator":0})
        with self.assertRaises(ValidationError):evidence.action_submit()
        evidence.write({"denominator":10})
        self.assertFalse(self.env["dmc.trade.kpi.evidence"].with_user(self.inspector).search([("id","=",evidence.id)]))
        with self.assertRaises(AccessError):self.env["dmc.trade.kpi.evidence"].with_user(self.inspector).create(self._evidence_values(date_from=evidence.date_to))
        evidence.action_submit()
        reviewer_evidence=evidence.with_user(reviewer)
        reviewer_evidence.write({"rejection_reason":"Review rejected"})
        reviewer_evidence.action_reject()
        evidence.action_reset_draft()
        self.assertEqual(evidence.state,"draft")

    def test_11_native_finance_from_posted_ledger(self):
        from datetime import timedelta
        maker,reviewer=self._evidence_users()
        today=fields.Date.context_today(self.env["dmc.trade.kpi.evidence"])
        start=today.replace(day=1)
        company=self.env.company
        ac=self.env["account.account"]
        inventory=ac.create({"name":"QA inventory","code":"998811","account_type":"asset_current","company_ids":[fields.Command.set(company.ids)]})
        contra=ac.create({"name":"QA equity","code":"998812","account_type":"equity","company_ids":[fields.Command.set(company.ids)]})
        cogs=ac.create({"name":"QA COGS","code":"998813","account_type":"expense_direct_cost","company_ids":[fields.Command.set(company.ids)]})
        journal=self.env["account.journal"].create({"name":"QA native source journal","code":"QAKP","type":"general","company_id":company.id})
        def post(date, debit, credit, value):
            move=self.env["account.move"].create({"journal_id":journal.id,"date":date,"company_id":company.id,
                "line_ids":[fields.Command.create({"account_id":debit.id,"name":"QA","debit":value}),fields.Command.create({"account_id":credit.id,"name":"QA","credit":value})]})
            move.action_post()
        post(start-timedelta(days=1),inventory,contra,1000)
        post(today,cogs,inventory,200)
        records=self.env["dmc.trade.kpi.evidence"].with_user(maker)
        for code,expected in [("FIN07",800),("INV05",200/900),("INV06",900*(today-start).days/200+900/200)]:
            evidence=records.create(self._evidence_values(code=code,inventory_account_ids=[fields.Command.set(inventory.ids)]))
            evidence.action_submit()
            evidence.with_user(reviewer).action_approve()
            self.assertAlmostEqual(evidence.result,expected,places=5)
        # Existence of source rows is not equivalent to evidence approval.
        self.assertEqual(records.search_count([("state","=","approved"),("code","in",["FIN07","INV05","INV06"])]),3)

    def test_12_all_operational_indicators_and_units(self):
        from ..models.performance import GROUPS
        groups="base.group_user,mgmtsystem.group_mgmtsystem_user,"+",".join(sorted(set(GROUPS.values())))
        maker=new_test_user(self.env,login="dmc_all_sources_maker",groups=groups,company_id=self.env.company.id)
        reviewer=new_test_user(self.env,login="dmc_all_sources_reviewer",groups=groups+",mgmtsystem.group_mgmtsystem_user_manager",company_id=self.env.company.id)
        records=self.env['dmc.trade.kpi.evidence'].with_user(maker)
        data={"INV04":(9,10,90),"HR04":(8,160,5),"HR05":(2,10,20),
              "SAL05":(8,10,80),"PUR06":(7,10,70),"LOG04":(36,3,12),
              "LOG05":(96,4,24),"TRA04":(60,80,75),"TRA05":(500,20,25),
              "TRA06":(300,15,20)}
        for code,(num,den,expected) in data.items():
            record=records.create(self._evidence_values(code=code,numerator=num,denominator=den,sample_count=10))
            record.action_submit()
            record.with_user(reviewer).action_approve()
            self.assertAlmostEqual(record.result,expected)
        review=self.env["dmc.trade.kpi.review"].with_user(maker).create({})
        review.action_calculate()
        for code,(_,_,expected) in data.items():
            line=review.line_ids.filtered(lambda x:x.code==code)
            self.assertEqual(line.status,"verified")
            self.assertAlmostEqual(line.value,expected)
        self.assertEqual(review.line_ids.filtered(lambda x:x.code=="TRA05").unit,"money_ton")
        self.assertEqual(review.line_ids.filtered(lambda x:x.code=="TRA06").unit,"money_m3")

    def test_13_dso_native_posted_invoice(self):
        from datetime import timedelta
        maker,reviewer=self._evidence_users()
        today=fields.Date.context_today(self.env["dmc.trade.kpi.evidence"])
        start=today.replace(day=1)
        c=self.env.company
        ac=self.env["account.account"]
        receivable=ac.create({"name":"QA trade receivable","code":"998821","account_type":"asset_receivable","reconcile":True,"company_ids":[fields.Command.set(c.ids)]})
        equity=ac.create({"name":"QA opening equity","code":"998822","account_type":"equity","company_ids":[fields.Command.set(c.ids)]})
        income=ac.create({"name":"QA trade sales","code":"998823","account_type":"income","company_ids":[fields.Command.set(c.ids)]})
        journal=self.env["account.journal"].create({"name":"QA credit ledger","code":"QAKR","type":"general","company_id":c.id})
        sj=self.env["account.journal"].create({"name":"QA invoices","code":"QAKS","type":"sale","company_id":c.id,"default_account_id":income.id})
        partner=self.env["res.partner"].create({"name":"QA credit customer","property_account_receivable_id":receivable.id})
        term=self.env["account.payment.term"].create({"name":"QA 30 day credit","company_id":c.id,"line_ids":[fields.Command.create({"value":"percent","value_amount":100,"nb_days":30})]})
        opening=self.env["account.move"].create({"journal_id":journal.id,"company_id":c.id,"date":start-timedelta(days=1),
            "line_ids":[fields.Command.create({"name":"QA opening","partner_id":partner.id,"account_id":receivable.id,"debit":500,"date_maturity":start}),fields.Command.create({"name":"QA","account_id":equity.id,"credit":500})]})
        opening.action_post()
        inv=self.env["account.move"].create({"move_type":"out_invoice","journal_id":sj.id,"company_id":c.id,"partner_id":partner.id,"invoice_date":today,"date":today,"invoice_payment_term_id":term.id,
            "invoice_line_ids":[fields.Command.create({"name":"QA credit sale","account_id":income.id,"quantity":1,"price_unit":200,"tax_ids":[fields.Command.clear()]})]})
        inv.action_post()
        source=self.env["dmc.trade.kpi.evidence"].with_user(maker).create(self._evidence_values(code="COL05",receivable_account_ids=[fields.Command.set(receivable.ids)],credit_term_ids=[fields.Command.set(term.ids)]))
        source.action_submit()
        source.with_user(reviewer).action_approve()
        self.assertAlmostEqual(source.result,600*((today-start).days+1)/200,places=5)


    def test_14_targets_require_independent_approval(self):
        maker=new_test_user(self.env,login="dmc_target_maker",groups="base.group_user,stock.group_stock_manager,mgmtsystem.group_mgmtsystem_manager",company_id=self.env.company.id)
        reviewer=new_test_user(self.env,login="dmc_target_reviewer",groups="base.group_user,stock.group_stock_manager,mgmtsystem.group_mgmtsystem_manager,mgmtsystem.group_mgmtsystem_user_manager",company_id=self.env.company.id)
        review=self.env["dmc.trade.kpi.review"].with_user(maker).create({})
        target=self.env["dmc.trade.kpi.target"].with_user(maker).create(dict(company_id=self.env.company.id,definition_id=self.env.ref("dmc_trade_quality.kpi_inv02").id,date_from=review.date_from,date_to=review.date_to,value=3,reason="QA target decision",approval_ref="QA-BOARD-1"))
        review.action_calculate()
        self.assertFalse(review.line_ids.filtered(lambda l:l.code=="INV02").target_set)
        target.action_submit()
        with self.assertRaises(AccessError):target.action_approve()
        with self.assertRaises(AccessError):target.write({"value":100})
        target.with_user(reviewer).action_approve()
        review.action_calculate()
        self.assertTrue(review.line_ids.filtered(lambda l:l.code=="INV02").target_set)
        self.assertEqual(review.line_ids.filtered(lambda l:l.code=="INV02").target,3)
        with self.assertRaises(AccessError):target.unlink()
        with self.assertRaises(AccessError):target.write({"state":"draft"})

    def test_15_close_reconciliation_real_ledger_and_cutoff(self):
        import base64
        from datetime import timedelta
        maker,reviewer=self._evidence_users()
        company=self.env.company
        today=fields.Date.context_today(self.env['dmc.audit.financial.close'])
        cutoff=today-timedelta(days=1)
        ac=self.env['account.account']
        inventory=ac.create({'name':'QA inventory close','code':'998821','account_type':'asset_current','company_ids':[fields.Command.set(company.ids)]})
        equity=ac.create({'name':'QA equity close','code':'998822','account_type':'equity','company_ids':[fields.Command.set(company.ids)]})
        j=self.env['account.journal'].create({'name':'QA close journal','code':'QACL','type':'general','company_id':company.id})
        def post(day,value):
            m=self.env['account.move'].create({'journal_id':j.id,'date':day,'company_id':company.id,'line_ids':[fields.Command.create({'account_id':inventory.id,'name':'QA','debit':value}),fields.Command.create({'account_id':equity.id,'name':'QA','credit':value})]})
            m.action_post()
        post(cutoff,1000)
        post(today,200)
        close=self.env['dmc.audit.financial.close'].with_user(maker).create({'name':'QA reconciliation','company_id':company.id,'category':'inventory','cutoff':cutoff,'account_id':inventory.id,'source_ref':'QA subledger 1','source_file':base64.b64encode(b'QA only'), 'source_amount':980,'scope':'QA one account cutoff'})
        close.action_compute()
        self.assertEqual(close.ledger_amount,1000)
        self.assertEqual(close.variance,20)
        self.assertEqual(close.population,1)
        self.assertEqual(close.match_state,'difference')
        with self.assertRaises(ValidationError):close.action_submit()
        close.write({'difference_reason':'QA mismatch','action_owner_id':maker.id,'action_due':today,'action_ref':'QA follow up'})
        close.action_submit()
        with self.assertRaises(AccessError):close.action_approve()
        with self.assertRaises(AccessError):close.write({'source_amount':1000})
        close.with_user(reviewer).action_approve()
        self.assertEqual(close.state,'approved')
        self.assertEqual(close.match_state,'difference')
        self.assertEqual(close.approved_by,reviewer)
        with self.assertRaises(AccessError):close.unlink()

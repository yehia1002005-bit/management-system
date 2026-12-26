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

    def test_quality_policy_and_default_guard(self):
        with self.assertRaises(AccessError):
            self.env['stock.picking'].with_user(self.inspector).with_context(default_dmc_trade_quality_required=True).create({'picking_type_id':self.pick.picking_type_id.id})
        with self.assertRaises(AccessError):
            self.pick.with_user(self.approver).write({'dmc_trade_quality_required':False})
        maker=new_test_user(self.env,login='dmc_qpolicy_maker',groups='base.group_user,mgmtsystem.group_mgmtsystem_manager,stock.group_stock_manager',company_id=self.env.company.id)
        checker=new_test_user(self.env,login='dmc_qpolicy_checker',groups='base.group_user,mgmtsystem.group_mgmtsystem_manager,stock.group_stock_manager',company_id=self.env.company.id)
        p=self.env['dmc.quality.policy'].with_user(maker).create({'name':'QA requirement','company_id':self.env.company.id,'operation':'incoming','product_id':self.product.id,'reason':'contract QA'})
        with self.assertRaises(AccessError): p.action_approve()
        p.with_user(checker).action_approve()
        with self.assertRaises(AccessError): p.write({'reason':'changed'})
        pick2=self.env['stock.picking'].create({'picking_type_id':self.wh.in_type_id.id,'location_id':self.pick.location_id.id,'location_dest_id':self.pick.location_dest_id.id,'partner_id':self.partner.id,'dmc_trade_quality_required':False})
        move2=self.env['stock.move'].create({'picking_id':pick2.id,'product_id':self.product.id,'product_uom_qty':5,'product_uom':self.product.uom_id.id,'location_id':pick2.location_id.id,'location_dest_id':pick2.location_dest_id.id})
        pick2.action_confirm()
        line2=move2.move_line_ids[:1] or self.env['stock.move.line'].create({'picking_id':pick2.id,'move_id':move2.id,'product_id':self.product.id,'product_uom_id':self.product.uom_id.id,'quantity':5,'location_id':pick2.location_id.id,'location_dest_id':pick2.location_dest_id.id})
        line2.quantity=5
        self.assertFalse(pick2.dmc_trade_quality_required)
        with self.assertRaises(ValidationError):pick2._dmc_check_quality_gate()

    def test_quality_exception_independence_and_fingerprint(self):
        ex=self.env['dmc.quality.exception'].with_user(self.inspector).create({'name':'QA concession','move_line_id':self.ml.id,'reason':'QA confirmed variance','evidence':b'cWE='})
        with self.assertRaises(AccessError):ex.action_approve()
        with self.assertRaises(AccessError):ex.write({'state':'approved'})
        ex.with_user(self.approver).action_approve();self.pick._dmc_check_quality_gate()
        self.ml.quantity+=1
        with self.assertRaises(ValidationError):self.pick._dmc_check_quality_gate()

    def test_quality_nc_link_and_close_integrity(self):
        ins=self._inspection();self._submit(ins,True)
        rev=ins.with_user(self.approver);rev.write({'rejection_reason':'QA defect'});rev.action_reject();nc=rev.nonconformity_id
        with self.assertRaises(AccessError):nc.write({'dmc_trade_inspection_id':False})
        with self.assertRaises(AccessError):nc.write({'closing_date':fields.Datetime.now()})
        stage=self.env['mgmtsystem.nonconformity.stage'].search([('state','=','done')],limit=1)
        with self.assertRaises(AccessError):nc.write({'stage_id':stage.id})
        with self.assertRaises(AccessError):nc.with_user(self.approver).action_dmc_capa_close()

    def test_quality_numeric_limits_and_calibration(self):
        from datetime import timedelta
        day=fields.Date.context_today(self.env['dmc.quality.calibration'])
        self.template=self.env['dmc.trade.quality.template'].create({'name':'QA numeric template','material':'steel','phase':'receipt','company_id':self.env.company.id,'dmc_specification_ref':'QA contract','dmc_effective_date':day,'line_ids':[fields.Command.create({'name':'QA width','mandatory':True,'dmc_numeric':True,'dmc_unit':'mm','dmc_lower':8,'dmc_upper':12,'dmc_calibration_required':True})]})
        rule=self.template.line_ids[0]
        cert=self.env['dmc.quality.calibration'].with_user(self.inspector).create({'name':'QA gauge','company_id':self.env.company.id,'instrument_serial':'QA-SN','certificate_ref':'QA-CERT','calibrated_date':day-timedelta(days=2),'valid_until':day+timedelta(days=1),'lab':'QA lab','evidence':b'cWE='})
        with self.assertRaises(AccessError):cert.action_approve()
        cert.with_user(self.approver).action_approve()
        ins=self._inspection();line=ins.line_ids.filtered(lambda l:l.dmc_template_line_id==rule);self.assertEqual(len(line),1)
        ins.line_ids.write({'result':'pass'})
        with self.assertRaises(ValidationError):ins.action_submit()
        line.write({'dmc_numeric_recorded':True,'dmc_numeric_value':15,'dmc_calibration_id':cert.id})
        with self.assertRaises(ValidationError):ins.action_submit()
        line.dmc_numeric_value=10;ins.action_submit();ins.with_user(self.approver).action_accept()
        with self.assertRaises(AccessError):rule.write({'dmc_upper':20})
        with self.assertRaises(AccessError):cert.write({'valid_until':day+timedelta(days=10)})

    def test_quality_supplier_confirmation_guard(self):
        from datetime import timedelta
        day=fields.Date.context_today(self.env['purchase.order'])
        manager=new_test_user(self.env,login='dmc_qual_policy_manager',groups='base.group_user,base.group_system,mgmtsystem.group_mgmtsystem_manager',company_id=self.env.company.id)
        self.env.company.with_user(manager).write({'dmc_quality_require_qualification':True})
        p=self.env['purchase.order'].create({'partner_id':self.partner.id,'company_id':self.env.company.id,'order_line':[fields.Command.create({'product_id':self.product.id,'name':'QA','product_qty':3,'product_uom_id':self.product.uom_id.id,'price_unit':10,'date_planned':fields.Datetime.now()})]})
        with self.assertRaises(ValidationError):p.button_confirm()
        q=self.env['dmc.quality.supplier.qualification'].with_user(self.inspector).create({'name':'QA supplier approval','company_id':self.env.company.id,'partner_id':self.partner.id,'product_id':self.product.id,'valid_from':day-timedelta(days=1),'valid_until':day+timedelta(days=1),'assessment':'QA criteria verified','evidence':b'cWE='})
        with self.assertRaises(AccessError):q.action_approve()
        q.with_user(self.approver).action_approve();p.button_confirm();self.assertIn(p.state,('purchase','to approve'))

    def test_quality_complaint_closure_requires_evidence(self):
        day=fields.Date.context_today(self.env['dmc.quality.complaint'])
        c=self.env['dmc.quality.complaint'].with_user(self.inspector).create({'name':'QA complaint','company_id':self.env.company.id,'partner_id':self.partner.id,'description':'QA defect','due_date':day})
        with self.assertRaises(ValidationError):c.action_create_nc()
        c.write({'manager_id':self.inspector.id})
        with self.assertRaises(ValidationError):c.action_create_nc()
        c.write({'manager_id':self.approver.id})
        c.action_create_nc();self.assertTrue(c.nonconformity_id);self.assertEqual(c.nonconformity_id.res_id,c.id)
        self.assertEqual(c.nonconformity_id.manager_user_id,self.approver)
        with self.assertRaises(AccessError):c.write({'manager_id':self.inspector.id})
        with self.assertRaises(ValidationError):c.with_user(self.approver).action_approve()
        with self.assertRaises(AccessError):c.write({'nonconformity_id':False})
        with self.assertRaises(ValidationError):c.action_create_nc()

    def test_quality_document_revision_snapshot(self):
        day=fields.Date.context_today(self.env['dmc.quality.document.revision']);doc_user=new_test_user(self.env,login='dmc_qdoc_reviewer',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager,document_knowledge.group_document_user',company_id=self.env.company.id)
        page=self.env['document.page'].create({'name':'QA quality procedure','company_id':self.env.company.id,'type':'content','content':'<p>QA procedure rev 1</p>'})
        history=page.history_head;self.assertTrue(history)
        d=self.env['dmc.quality.document.revision'].create({'name':'QA controlled document','company_id':self.env.company.id,'page_id':page.id,'history_id':history.id,'revision':'1','effective_date':day,'change_reason':'QA initial'})
        d.with_user(doc_user).action_approve();self.assertIn('QA procedure rev 1',d.approved_content);self.assertTrue(d.current)
        with self.assertRaises(AccessError):d.write({'approved_content':'changed'})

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

    def test_inspection_line_effective_parent_protection(self):
        ins=self._inspection()
        lines=self.env['dmc.trade.quality.line'].with_user(self.inspector)
        extra=lines.with_context(default_inspection_id=ins.id).create({'name':'QA extra draft check','mandatory':False})
        self.assertEqual(extra.inspection_id,ins)
        extra.unlink()
        self._submit(ins)
        old=ins.line_ids
        with self.assertRaises(AccessError):lines.with_context(default_inspection_id=ins.id).create({'name':'QA hidden injection'})
        with self.assertRaises(AccessError):lines.create({'name':'QA explicit injection','inspection_id':ins.id})
        ins.with_user(self.approver).action_accept()
        with self.assertRaises(AccessError):lines.with_context(default_inspection_id=ins.id).create({'name':'QA approved injection'})
        self.assertEqual(ins.line_ids,old)
        with self.assertRaises(AccessError):self.env['dmc.trade.quality.inspection'].with_user(self.inspector).with_context(default_state='accepted').create({'partner_id':self.partner.id,'phase':'receipt','material':'steel'})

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
        self.assertEqual(len(catalog),154)
        self.assertEqual(len(catalog.filtered(lambda x:x.basis=="verified")),25)
        quality_codes={f"QMS{i:02d}" for i in range(1,7)}
        control_codes={f"CTL{i:02d}" for i in range(1,7)}
        new_codes=quality_codes | control_codes
        self.assertEqual(set(catalog.filtered(lambda d:d.code.startswith(("QMS","CTL"))).mapped("code")),new_codes)
        self.assertTrue(all(d.basis in ("period","snapshot") for d in catalog.filtered(lambda d:d.code in new_codes)))
        review=self.env["dmc.trade.kpi.review"].with_user(self.inspector).create({})
        review.action_calculate()
        self.assertEqual(len(review.line_ids),154)
        self.assertEqual(set(review.line_ids.mapped("code")),set(catalog.mapped("code")))
        fin=review.line_ids.filtered(lambda l:l.area=="finance" or l.code in control_codes)
        self.assertTrue(fin and all(l.status=="restricted" for l in fin))
        self.assertTrue(all(l.value_display=="—" for l in fin))
        quality=review.line_ids.filtered(lambda l:l.code in quality_codes)
        self.assertEqual(set(quality.mapped("code")),quality_codes)
        self.assertTrue(all(l.status!="restricted" for l in quality.filtered(lambda l:l.code in {"QMS01","QMS02","QMS03"})))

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
        groups="base.group_user,mgmtsystem.group_mgmtsystem_user,hr_attendance.group_hr_attendance_manager,hr_holidays.group_hr_holidays_manager,"+",".join(sorted(set(GROUPS.values())))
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

    def test_16_native_count_accuracy_from_applied_inventory(self):
        from odoo.tools.float_utils import float_compare
        maker,reviewer=self._evidence_users()
        qmodel=self.env['stock.quant'].with_context(inventory_mode=True)
        location=self.wh.lot_stock_id
        uom=self.env.ref('uom.product_uom_kgm')
        products=self.env['product.product'].create([
            {'name':name,'is_storable':True,'uom_id':uom.id}
            for name in ('QA count match','QA count shortage','QA count pending')])
        for product in products:
            qmodel._update_available_quantity(product,location,10000)
        quants=[qmodel.search([('product_id','=',product.id),('location_id','=',location.id)],limit=1) for product in products]
        for q,qty in zip(quants[:2],[10000,9800]):
            q.inventory_quantity=qty
            q.action_apply_inventory()
        # A third item is pending; it has not been applied, so it contributes no evidence.
        quants[2].inventory_quantity=10000
        evidence_model=self.env['dmc.kpi.inventory.count']
        domain=[('product_id','in',products.ids)]
        first=evidence_model.search(domain)
        self.assertEqual(len(first),2)
        self.assertEqual(len(first.filtered('matched')),1)
        self.assertEqual(set(first.mapped('counted')),{10000,9800})
        # Matching a recount after a shortage correction creates a new event, not a new first pass.
        quants[1].inventory_quantity=9800
        quants[1].action_apply_inventory()
        evidence=evidence_model.search(domain)
        self.assertEqual(len(evidence),3)
        self.assertEqual(len(evidence.filtered('matched')),2)
        self.assertEqual(len(first.filtered('matched')),1)
        self.assertNotIn(products[2],evidence.product_id)
        with self.assertRaises(AccessError):evidence.write({'matched':True})
        today=fields.Date.context_today(self.env['dmc.trade.kpi.evidence'])
        source=self.env['dmc.trade.kpi.evidence'].with_user(maker).create(self._evidence_values(date_from=today,date_to=today,operational_native=True))
        source.action_submit()
        source.with_user(reviewer).action_approve()
        self.assertAlmostEqual(source.result,200/3,places=5)
        self.assertEqual(source.sample_count,3)
        self.assertEqual((source.numerator,source.denominator),(2,3))
        self.assertIn('إعادة الجرد',source.denominator_label)
        board=self.env['dmc.warehouse.performance'].create({'company_id':self.env.company.id,'warehouse_id':self.wh.id,'date_from':today,'date_to':today})
        board.action_calculate()
        self.assertEqual((board.count_matched,board.count_rows),(2,3))
        self.assertEqual(board.count_accuracy,'66.67%')
        self.assertEqual(evidence_model.search(board.action_count_source()['domain']),evidence)
        review=self.env['dmc.trade.kpi.review'].with_user(maker).create({'area_filter':'inventory','date_from':today,'date_to':today})
        review.action_calculate()
        row=review.line_ids.filtered(lambda r:r.code=='INV04')
        self.assertIn('مطابقة بنود الجرد المطبقة',row.detail)
        self.assertIn('2/3',row.detail)
        # The original ledger quantities reflect the shortage once; a matched recount changes no stock.
        for product,qty in zip(products,[10000,9800,10000]):
            self.assertTrue(float_compare(qmodel._get_available_quantity(product,location),qty,precision_rounding=product.uom_id.rounding)==0)

    def test_17_native_employee_turnover_dated_contracts(self):
        from datetime import timedelta
        company=self.env['res.company'].create({'name':'QA turnover company'})
        today=fields.Date.context_today(self.env['hr.employee'])
        start=today-timedelta(days=10)
        end=today-timedelta(days=2)
        base={'company_id':company.id,'contract_date_start':start-timedelta(days=30)}
        employees=self.env['hr.employee'].with_company(company).create([dict(base,name='QA ongoing'),dict(base,name='QA departed',contract_date_end=end,departure_date=end)])
        self.assertEqual(len(employees.mapped('version_id')),2)
        groups='base.group_user,hr.group_hr_manager,mgmtsystem.group_mgmtsystem_user'
        maker=new_test_user(self.env,login='dmc_turnover_maker',groups=groups,company_id=company.id,company_ids=[fields.Command.set(company.ids)])
        reviewer=new_test_user(self.env,login='dmc_turnover_reviewer',groups=groups+',mgmtsystem.group_mgmtsystem_user_manager',company_id=company.id,company_ids=[fields.Command.set(company.ids)])
        vals=self._evidence_values(code='HR05',company_id=company.id,date_from=start,date_to=today,operational_native=True)
        source=self.env['dmc.trade.kpi.evidence'].with_user(maker).with_company(company).create(vals)
        source.action_submit()
        self.assertEqual(source.numerator,1)
        self.assertEqual(source.denominator,1.5)
        source.with_user(reviewer).action_approve()
        self.assertAlmostEqual(source.result,100/1.5,places=5)

    def test_18_supplier_perfect_orders_native_receipts_and_quality(self):
        from datetime import timedelta
        today=fields.Date.context_today(self.env['purchase.order'])
        due=fields.Datetime.now()+timedelta(minutes=10)
        product=self.env['product.product'].create({'name':'QA perfect order product','is_storable':True,'dmc_trade_material':'steel','purchase_ok':True})
        vendor=self.env['res.partner'].create({'name':'QA perfect supplier'})
        orders=self.env['purchase.order'].create([
            {'partner_id':vendor.id,'company_id':self.env.company.id,'order_line':[fields.Command.create({'product_id':product.id,'name':'QA quantity 10','product_qty':10,'product_uom_id':product.uom_id.id,'price_unit':1,'date_planned':due})]},
            {'partner_id':vendor.id,'company_id':self.env.company.id,'order_line':[fields.Command.create({'product_id':product.id,'name':'QA overdue quantity 10','product_qty':10,'product_uom_id':product.uom_id.id,'price_unit':1,'date_planned':due})]},
        ])
        orders.button_confirm()
        p=orders[0].picking_ids[0]
        p.move_ids.quantity=10;p.move_ids.picked=True
        ml=p.move_line_ids[0]
        ins=self.env['dmc.trade.quality.inspection'].with_user(self.inspector).create({'company_id':self.env.company.id,'partner_id':vendor.id,'purchase_id':orders[0].id,'picking_id':p.id,'move_line_id':ml.id,'product_id':product.id,'material':'steel','phase':'receipt','template_id':self.template.id,'packing_list_ref':'QA-PACK','certificate_ref':'QA-CERT'})
        ins.action_load_template();ins.line_ids.write({'result':'pass'});ins.action_submit();ins.with_user(self.approver).action_accept()
        p.with_context(skip_backorder=True,cancel_backorder=True).button_validate()
        self.assertEqual(p.state,'done')
        groups='base.group_user,purchase.group_purchase_manager,stock.group_stock_user,mgmtsystem.group_mgmtsystem_user'
        maker=new_test_user(self.env,login='dmc_perfect_purchase_maker',groups=groups,company_id=self.env.company.id)
        reviewer=new_test_user(self.env,login='dmc_perfect_purchase_reviewer',groups=groups+',mgmtsystem.group_mgmtsystem_user_manager',company_id=self.env.company.id)
        source=self.env['dmc.trade.kpi.evidence'].with_user(maker).create(self._evidence_values(code='PUR06',date_from=today,date_to=today,operational_native=True))
        source.action_submit();source.with_user(reviewer).action_approve()
        self.assertEqual(source.result,50)
        self.assertEqual(source.sample_count,2)

    def test_19_absence_native_calendar_and_attendance(self):
        from datetime import datetime,time,timedelta
        c=self.env['res.company'].create({'name':'QA attendance company'})
        day=fields.Date.today()-timedelta(days=1)
        cal=self.env['resource.calendar'].with_company(c).create({'name':'QA fixed workday','company_id':c.id,'tz':'UTC','attendance_ids':[fields.Command.create({'name':'QA morning','dayofweek':str(day.weekday()),'hour_from':8,'hour_to':12,'day_period':'morning'}),fields.Command.create({'name':'QA afternoon','dayofweek':str(day.weekday()),'hour_from':13,'hour_to':17,'day_period':'afternoon'})]})
        emp=self.env['hr.employee'].with_company(c).create({'name':'QA attendance employee','company_id':c.id,'contract_date_start':day-timedelta(days=30),'resource_calendar_id':cal.id})
        self.env['hr.attendance'].with_company(c).create({'employee_id':emp.id,'check_in':datetime.combine(day,time(8)),'check_out':datetime.combine(day,time(12))})
        groups='base.group_user,hr.group_hr_manager,hr_attendance.group_hr_attendance_manager,hr_holidays.group_hr_holidays_manager,mgmtsystem.group_mgmtsystem_user'
        maker=new_test_user(self.env,login='dmc_absence_maker',groups=groups,company_id=c.id,company_ids=[fields.Command.set(c.ids)])
        reviewer=new_test_user(self.env,login='dmc_absence_reviewer',groups=groups+',mgmtsystem.group_mgmtsystem_user_manager',company_id=c.id,company_ids=[fields.Command.set(c.ids)])
        source=self.env['dmc.trade.kpi.evidence'].with_user(maker).with_company(c).create(self._evidence_values(code='HR04',company_id=c.id,date_from=day,date_to=day,operational_native=True))
        source.action_submit()
        self.assertAlmostEqual(source.denominator,8,places=4)
        self.assertAlmostEqual(source.numerator,4,places=4)
        source.with_user(reviewer).action_approve()
        self.assertAlmostEqual(source.result,50,places=4)

    def test_20_warehouse_dashboard_native_source_and_area_filter(self):
        ins=self._inspection();self._submit(ins);ins.with_user(self.approver).action_accept()
        self.pick.with_context(skip_backorder=True,cancel_backorder=True).button_validate()
        self.assertEqual(self.pick.state,'done')
        today=fields.Date.context_today(self.env['dmc.warehouse.performance'])
        board=self.env['dmc.warehouse.performance'].create({'company_id':self.env.company.id,'warehouse_id':self.wh.id,'date_from':today,'date_to':today})
        board.action_calculate()
        self.assertGreaterEqual(board.received,1)
        self.assertIn(self.pick,self.env['stock.picking'].search(board.action_stock_source()['domain']))
        review=self.env['dmc.trade.kpi.review'].create({'area_filter':'inventory'})
        review.action_calculate()
        self.assertTrue(review.line_ids)
        self.assertEqual(set(review.line_ids.mapped('area')),{'inventory'})
        self.assertEqual(review.measured_count+review.blocked_count+review.restricted_count,len(review.line_ids))


    def test_21_period_timezone_utc_and_aden_boundaries(self):
        from datetime import date, datetime
        day=date(2020,12,23)
        self.env.user.tz=False
        board=self.env['dmc.warehouse.performance'].with_context(tz=False).create({
            'company_id':self.env.company.id,'warehouse_id':self.wh.id,
            'date_from':day,'date_to':day})
        self.assertEqual(board.timezone,'UTC')
        self.assertEqual(board._bounds(),(datetime(2020,12,23),datetime(2020,12,24)))
        local=self.env['dmc.warehouse.performance'].with_context(tz='Asia/Aden').create({
            'company_id':self.env.company.id,'warehouse_id':self.wh.id,
            'date_from':day,'date_to':day})
        self.assertEqual(local.timezone,'Asia/Aden')
        self.assertEqual(local._bounds(),(datetime(2020,12,22,21),datetime(2020,12,23,21)))
        self.assertLess(datetime(2020,12,23,22,30),board._bounds()[1])
        self.assertGreaterEqual(datetime(2020,12,23,22,30),local._bounds()[1])

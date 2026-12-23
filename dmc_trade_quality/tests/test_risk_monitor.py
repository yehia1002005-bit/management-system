from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError,ValidationError
from odoo.tests import TransactionCase,tagged
from odoo.tests.common import new_test_user
from ..models.performance import MetricEngine

@tagged('post_install','-at_install')
class TestRiskMonitor(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c=cls.env.company;cls.today=fields.Date.today()
        cls.manager=new_test_user(cls.env,login='dmc_risk_finance_qa',groups='base.group_user,account.group_account_manager,mgmtsystem.group_mgmtsystem_viewer',company_id=c.id)
        cls.reviewer=new_test_user(cls.env,login='dmc_risk_finance_rev_qa',groups='base.group_user,account.group_account_manager,mgmtsystem.group_mgmtsystem_viewer',company_id=c.id)
        cls.viewer=new_test_user(cls.env,login='dmc_risk_viewer_qa',groups='base.group_user,mgmtsystem.group_mgmtsystem_viewer',company_id=c.id)
        cls.partner=cls.env['res.partner'].create({'name':'QA credit customer monitor'})
        cls.second=cls.env['res.partner'].create({'name':'QA credit customer 2 monitor'})
        a=cls.env['account.account']
        cls.ar=a.create({'name':'QA test receivable monitor','code':'98765421','account_type':'asset_receivable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        cls.clearing=a.create({'name':'QA test clearing monitor','code':'98765422','account_type':'equity','company_ids':[fields.Command.set(c.ids)]})
        cls.journal=cls.env['account.journal'].create({'name':'QA credit monitor','code':'QACM','type':'general','company_id':c.id})
    def _entry(self,partner,amount,days,posting_date=None):
        t=self.today
        vals={'name':'QA AR native entry','account_id':self.ar.id,'partner_id':partner.id,'date_maturity':t-timedelta(days=days)}
        vals.update({'debit':max(amount,0),'credit':max(-amount,0)})
        counter={'name':'QA counter','account_id':self.clearing.id,'debit':max(-amount,0),'credit':max(amount,0)}
        m=self.env['account.move'].create({'journal_id':self.journal.id,'date':posting_date or t,'line_ids':[fields.Command.create(vals),fields.Command.create(counter)]})
        m.action_post()
        return m.line_ids.filtered(lambda l:l.account_id==self.ar)
    def test_credit_buckets_and_drilldown(self):
        self._entry(self.partner,100,95);self._entry(self.partner,50,20);self._entry(self.partner,70,-5);self._entry(self.partner,-10,0)
        w=self.env['dmc.risk.monitor'].with_user(self.manager).create({'kind':'credit','partner_id':self.partner.id})
        w.action_calculate()
        self.assertEqual(w.population,4)
        self.assertEqual(w.total_amount,220)
        self.assertEqual(w.overdue_amount,150)
        self.assertEqual(w.credit_amount,10)
        rec=w.line_ids
        self.assertEqual((rec.days_over90,rec.days30,rec.current),(100,50,70))
        self.assertEqual(rec.action_source()['res_model'],'account.move.line')
        with self.assertRaises(AccessError):rec.write({'amount':1})
        with self.assertRaises(AccessError):w.write({'total_amount':1})
        w.write({'partner_id':self.second.id})
        self.assertFalse(w.calculated_at)
        self.assertFalse(w.line_ids)
        w.action_calculate();self.assertEqual(w.population,0)
    def test_permissions(self):
        w=self.env['dmc.risk.monitor'].with_user(self.viewer).create({'kind':'credit'})
        with self.assertRaises(AccessError):w.action_calculate()
        with self.assertRaises(AccessError):self.env['dmc.risk.monitor'].with_user(self.viewer).create({'kind':'credit','total_amount':100})
    def test_collection_independent_closure(self):
        l=self._entry(self.partner,100,20)
        case=self.env['dmc.collection.case'].with_user(self.manager).create({'move_line_id':l.id,'assigned_id':self.manager.id,'next_followup':self.today+timedelta(days=2),'note':'QA followup'})
        self.assertEqual(case.residual,100)
        with self.assertRaises(ValidationError):case.action_submit_close()
        with self.assertRaises(AccessError):case.write({'state':'closed'})
        c=self._entry(self.partner,-100,0);(l+c).reconcile()
        case.action_submit_close()
        with self.assertRaises(AccessError):case.action_validate_close()
        case.with_user(self.reviewer).action_validate_close()
        self.assertEqual(case.state,'closed')
        self.assertTrue(case.closed_by)
        self.assertTrue(case.currency_id.is_zero(case.residual))
    def test_collection_kpi_and_source(self):
        line=self._entry(self.partner,80,100)
        self.env['dmc.collection.case'].with_user(self.manager).create({'move_line_id':line.id,'assigned_id':self.manager.id,'next_followup':self.today-timedelta(days=1),'note':'QA followup past due'})
        r=self.env['dmc.trade.kpi.review'].with_user(self.manager).create({'area_filter':'collections'})
        e=MetricEngine(r)
        self.assertGreaterEqual(e.compute('COL07')[0],1)
        self.assertGreater(e.compute('COL09')[0],0)
    def test_split_receivable_current_snapshot_not_historical(self):
        first=self._entry(self.partner,400,20,self.today-timedelta(days=30))
        second=self._entry(self.partner,600,-20,self.today-timedelta(days=30))
        payment=self._entry(self.partner,-250,0,self.today-timedelta(days=10))
        (first+payment).reconcile()
        self.assertEqual(first.amount_residual,150)
        self.assertEqual(second.amount_residual,600)
        cutoff=self.today-timedelta(days=15)
        r=self.env['dmc.trade.kpi.review'].with_user(self.manager).create({'area_filter':'collections','date_from':cutoff.replace(day=1),'date_to':cutoff})
        r.action_calculate()
        col=r.line_ids.filtered(lambda l:l.code=='COL01')
        self.assertEqual(col.basis,'snapshot')
        self.assertIn('ليست رصيد نهاية الفترة',col.detail)
        self.assertIn(first.id,self.env['account.move.line'].search(col.action_open_source()['domain']).ids)
        self.assertIn(second.id,self.env['account.move.line'].search(col.action_open_source()['domain']).ids)
        self.assertNotIn(payment.id,self.env['account.move.line'].search(col.action_open_source()['domain']).ids)
        current=self.env['account.move.line'].search(col.action_open_source()['domain'])
        self.assertAlmostEqual(col.value,sum(current.mapped('amount_residual')))
        trend=self.env['dmc.grc.kpi.trend'].create({'company_id':self.env.company.id,'definition_id':col.definition_id.id,'date_from':cutoff.replace(day=1),'date_to':cutoff})
        with self.assertRaises(ValidationError):trend.action_graph()
        with self.assertRaises(ValidationError):trend.action_compare()

    def test_environment_risk_requires_evidence(self):
        m=self.env['dmc.audit.risk']
        process=self.env.ref('dmc_trade_quality.audit_process_env')
        rec=m.create({'name':'QA environmental assessment','company_id':self.env.company.id,'process_id':process.id,'owner_id':self.manager.id,'risk_event':'QA spill exposure','appetite':'QA approved limits','inherent_likelihood':3,'inherent_impact':5,'residual_likelihood':3,'residual_impact':5,'response':'accept','response_plan':'QA response','review_due':self.today+timedelta(days=10),'dmc_risk_category':'environment'})
        with self.assertRaises(ValidationError):rec.action_approve()
        rec.write({'dmc_risk_evidence':'QA assessed record','dmc_risk_indicator':'QA threshold documented','dmc_environment_aspect':'QA environmental impact','dmc_environment_obligation':'QA internal policy'})
        with self.assertRaises(AccessError):rec.action_approve()
        independent=new_test_user(self.env,login='dmc_environment_independent_1111',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=self.env.company.id)
        rec.with_user(independent).action_approve()
        w=self.env['dmc.risk.monitor'].create({'kind':'enterprise'});w.action_calculate()
        self.assertIn(rec.id,w.line_ids.filtered(lambda x:x.source_model=='dmc.audit.risk').mapped('source_id'))
    def test_inventory_source_and_no_mixed_units(self):
        ware=self.env['stock.warehouse'].search([('company_id','=',self.env.company.id)],limit=1)
        cat=self.env['product.category'].create({'name':'QA risk category inventory'})
        p=self.env['product.product'].create({'name':'QA risk negative stock','is_storable':True,'categ_id':cat.id})
        self.env['stock.quant']._update_available_quantity(p,ware.lot_stock_id,-5)
        w=self.env['dmc.risk.monitor'].create({'kind':'inventory','category_id':cat.id})
        w.action_calculate()
        l=w.line_ids.filtered(lambda r:r.product_id==p)
        self.assertEqual(l.qty,-5)
        self.assertEqual(l.severity,'high')
        self.assertEqual(l.uom_id,p.uom_id)
        self.assertEqual(l.action_source()['res_model'],'stock.quant')
    def test_price_discount_signal(self):
        cat=self.env['product.category'].create({'name':'QA price risk category'})
        p=self.env['product.product'].create({'name':'QA price risk service','type':'service','categ_id':cat.id})
        order=self.env['sale.order'].create({'partner_id':self.partner.id,'order_line':[fields.Command.create({'product_id':p.id,'product_uom_qty':1,'price_unit':100,'discount':20})]})
        order.action_confirm()
        w=self.env['dmc.risk.monitor'].create({'kind':'price','category_id':cat.id,'discount_limit':10})
        w.action_calculate()
        line=w.line_ids.filtered(lambda r:r.source_id==order.order_line.id)
        self.assertEqual(line.discount,20)
        self.assertEqual(line.severity,'medium')
        self.assertEqual(line.action_source()['res_model'],'sale.order.line')
    def test_hr_aggregate_anomalies(self):
        d=self.env['hr.department'].create({'name':'QA dept attendance risk','company_id':self.env.company.id})
        emp=self.env['hr.employee'].create({'name':'QA staff monitor','department_id':d.id,'company_id':self.env.company.id})
        self.env['hr.attendance'].create({'employee_id':emp.id,'check_in':fields.Datetime.now()-timedelta(hours=30)})
        w=self.env['dmc.risk.monitor'].create({'kind':'people','department_id':d.id})
        w.action_calculate()
        self.assertEqual(w.population,1)
        self.assertEqual(w.line_ids.department_id,d)
        self.assertNotIn(emp.name,w.line_ids.reference)
    def test_collection_alerts_repeat_safe(self):
        l=self._entry(self.partner,100,20)
        c=self.env['dmc.collection.case'].with_user(self.manager).create({'move_line_id':l.id,'assigned_id':self.manager.id,'next_followup':self.today-timedelta(days=8),'promise_date':self.today-timedelta(days=2),'promise_amount':50,'note':'QA pending'})
        model=self.env['dmc.audit.followup.signal']
        model._refresh(self.env.company);model._refresh(self.env.company)
        signals=model.search([('kind','in',['collection','promise']),('source_id','=',c.id)])
        self.assertEqual(len(signals),2)
        self.assertEqual(signals.filtered(lambda r:r.kind=='collection').escalation,'warning')
    def test_department_dashboard_scope_and_card_sources(self):
        from ..models.performance import AREAS
        R=self.env['dmc.trade.kpi.review']
        definitions=self.env['dmc.trade.kpi.definition']
        for code,label in AREAS:
            w=R.create({'area_filter':code})
            action=w.action_calculate()
            self.assertEqual(len(w.line_ids),definitions.search_count([('area','=',code)]))
            self.assertTrue(all(l.area==code for l in w.line_ids))
            self.assertIn(label,action['name'])
            self.assertEqual(w.dashboard_total,len(w.line_ids))
            self.assertLessEqual(w.dashboard_coverage,100)
        self._entry(self.partner,100,100)
        w=R.with_user(self.manager).create({'area_filter':'collections'})
        w.action_calculate()
        line=w.line_ids.filtered(lambda l:l.code=='COL09')
        self.assertEqual(line.status,'measured')
        self.assertEqual(line.card_status,'observed')
        self.assertEqual(line.action_open_source()['res_model'],'account.move.line')
        self.assertEqual(line.action_reference()['res_model'],'dmc.trade.kpi.definition')
        self.assertEqual(w.dashboard_target_label,'—')
    def test_dashboard_restricted_source(self):
        w=self.env['dmc.trade.kpi.review'].with_user(self.viewer).create({'area_filter':'finance'})
        w.action_calculate()
        self.assertTrue(w.line_ids)
        self.assertTrue(all(l.card_status=='restricted' for l in w.line_ids))
        self.assertEqual(w.dashboard_coverage,0)
        with self.assertRaises(AccessError):w.line_ids[0].action_open_source()
    def test_empty_population_not_reported_as_data_coverage(self):
        w=self.env['dmc.trade.kpi.review'].with_user(self.manager).create({'area_filter':'collections'})
        w.action_calculate()
        measured=w.line_ids.filtered(lambda l:l.status in ('measured','verified'))
        populated=measured.filtered(lambda l:l.sample_count>0)
        self.assertEqual(w.dashboard_populated,len(populated))
        self.assertEqual(w.dashboard_zero_sample,len(measured-populated))
        self.assertAlmostEqual(w.dashboard_coverage,100*len(populated)/len(w.line_ids))
        self.assertAlmostEqual(w.dashboard_calculable_rate,100*len(measured)/len(w.line_ids))
        self.assertTrue(all(l.card_status=='empty' for l in measured-populated))
    def test_risk_creator_cannot_approve_another_owner(self):
        maker=new_test_user(self.env,login='dmc_risk_maker_sod1111',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=self.env.company.id)
        reviewer=new_test_user(self.env,login='dmc_risk_reviewer_sod1111',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=self.env.company.id)
        r=self.env['dmc.audit.risk'].with_user(maker).create({'name':'QA independence','company_id':self.env.company.id,'process_id':self.env.ref('dmc_trade_quality.audit_process_inv').id,'risk_event':'QA','owner_id':self.viewer.id,'appetite':'QA','inherent_likelihood':3,'inherent_impact':5,'residual_likelihood':3,'residual_impact':5,'response':'accept','response_plan':'QA','review_due':self.today+timedelta(days=5)})
        with self.assertRaises(AccessError):r.action_approve()
        with self.assertRaises(AccessError):r.write({'create_uid':reviewer.id})
        r.with_user(reviewer).action_approve()
        self.assertEqual(r.approved_by,reviewer)
        self.assertEqual(r.create_uid,maker)
    def test_arabic_management_report_templates(self):
        import shutil,subprocess,tempfile
        from pathlib import Path
        from lxml import html
        c=self.env.company
        ln=self._entry(self.partner,90,15)
        collection=self.env['dmc.collection.case'].with_user(self.manager).create({'move_line_id':ln.id,'assigned_id':self.manager.id,'next_followup':self.today,'note':'QA report only'})
        risk=self.env['dmc.audit.risk'].create({'name':'QA report risk','company_id':c.id,'process_id':self.env.ref('dmc_trade_quality.audit_process_inv').id,'risk_event':'QA','owner_id':self.viewer.id,'appetite':'QA','inherent_likelihood':3,'inherent_impact':4,'residual_likelihood':3,'residual_impact':4,'response':'accept','response_plan':'QA','review_due':self.today+timedelta(days=5)})
        review=self.env['mgmtsystem.review'].create({'name':'QA report review','date':fields.Datetime.now(),'company_id':c.id})
        reports=[('report_collection_case',collection,'تقرير متابعة التحصيل'),('report_risk_assessment',risk,'تقرير تقييم المخاطر'),('report_performance_review',review,'تقرير المراجعة الإدارية')]
        binary=shutil.which('wkhtmltopdf')
        for name,record,title in reports:
            content,fmt=self.env['ir.actions.report']._render_qweb_html('dmc_trade_quality.'+name,[record.id])
            self.assertEqual(fmt,'html')
            self.assertIn(title,content.decode('utf-8'))
            tree=html.fromstring(content)
            self.assertTrue(tree.xpath('//*[@dir="rtl"]'))
            if not binary:continue
            for node in tree.xpath('//link|//script|//iframe|//img[not(starts-with(@src,"data:"))]|//base'):
                if node.getparent() is not None:node.getparent().remove(node)
            with tempfile.TemporaryDirectory() as tmp:
                src=Path(tmp)/'report.html';dst=Path(tmp)/'report.pdf'
                src.write_bytes(html.tostring(tree,encoding='UTF-8',method='html'))
                p=subprocess.run([binary,'--quiet','--encoding','UTF-8','--disable-local-file-access','--load-error-handling','ignore',str(src),str(dst)],capture_output=True,timeout=30)
                self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace')[-1000:])
                self.assertTrue(dst.read_bytes().startswith(b'%PDF'))

    def test_receivable_close_and_current_snapshot_tie_out(self):
        import base64
        cutoff=self.today-timedelta(days=5)
        first=self._entry(self.partner,600,10,self.today-timedelta(days=20))
        second=self._entry(self.partner,400,-10,self.today-timedelta(days=20))
        payment=self._entry(self.partner,-300,0,self.today-timedelta(days=2))
        (first+payment).reconcile()
        partial=first.matched_credit_ids
        self.assertEqual(len(partial),1)
        self.assertEqual(partial.amount,300)
        self.assertGreater(partial.max_date,cutoff)
        self.assertEqual((first.amount_residual,second.amount_residual),(300,400))
        # This is a synthetic journal-item reconciliation, not an invoice UI test.
        posted=self.env['account.move.line'].search([('account_id','=',self.ar.id),
            ('parent_state','=','posted'),('date','<=',cutoff)])
        self.assertEqual(set(posted.ids),{first.id,second.id})
        self.assertEqual(sum(posted.mapped('balance')),1000)
        self.assertEqual(sum(posted.filtered(lambda l:l.date_maturity<=cutoff).mapped('balance')),600)
        close=self.env['dmc.audit.financial.close'].with_user(self.manager).create({
            'name':'QA cutoff receivables','category':'receivable','cutoff':cutoff,'account_id':self.ar.id,
            'source_ref':'QA synthetic native cutoff evidence','source_file':base64.b64encode(b'QA synthetic journal items only'),
            'source_amount':1000,'scope':'QA isolated account; settlement after cutoff excluded'})
        close.action_compute()
        self.assertEqual((close.ledger_amount,close.variance,close.population,close.match_state),(1000,0,2,'matched'))
        monitor=self.env['dmc.risk.monitor'].with_user(self.manager).create({'kind':'credit','partner_id':self.partner.id,
            'date_from':cutoff.replace(day=1),'date_to':cutoff})
        monitor.action_calculate()
        self.assertEqual((monitor.total_amount,monitor.overdue_amount),(700,300))
        self.assertEqual(monitor.line_ids.current,400)
        self.assertIn('لقطة حالية',monitor.note)
        review=self.env['dmc.trade.kpi.review'].with_user(self.manager).create({'area_filter':'collections','date_from':cutoff.replace(day=1),'date_to':cutoff})
        review.action_calculate()
        line=review.line_ids.filtered(lambda l:l.code=='COL01')
        self.assertEqual(line.basis,'snapshot')
        self.assertIn('ليست رصيد نهاية الفترة',line.detail)
        source=self.env['account.move.line'].search(line.action_open_source()['domain']).filtered(lambda r:r.account_id==self.ar)
        self.assertEqual(set(source.ids),{first.id,second.id})
        self.assertEqual(sum(source.mapped('amount_residual')),700)

    def test_financial_control_effective_defaults(self):
        for name,context in [
            ('dmc.audit.financial.close',{'default_state':'approved'}),
            ('dmc.audit.financial.close',{'default_ledger_amount':1000}),
            ('dmc.trade.kpi.evidence',{'default_state':'approved'}),
            ('dmc.trade.kpi.evidence',{'default_result':100}),
            ('dmc.trade.kpi.target',{'default_state':'approved'}),
            ('dmc.collection.case',{'default_state':'closed'}),
            ('dmc.collection.case',{'default_closed_by':self.reviewer.id}),
            ('dmc.risk.monitor',{'default_total_amount':1000}),
        ]:
            with self.subTest(model=name,context=context):
                with self.assertRaises(AccessError):
                    self.env[name].with_user(self.manager).with_context(**context).create({})

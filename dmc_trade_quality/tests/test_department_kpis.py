# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from ..models.performance import MetricEngine, SourceUnavailable
from ..models.department_kpis import DEPARTMENT_CODES


@tagged('post_install', '-at_install')
class TestDepartmentKPIs(TransactionCase):
    def _review(self, area, user=None, company=None):
        model = self.env['dmc.trade.kpi.review']
        if user:
            model = model.with_user(user)
        return model.create({'company_id': (company or self.env.company).id, 'area_filter': area})

    def test_catalog_and_access_source_absence(self):
        defs = self.env['dmc.trade.kpi.definition'].search([('code','in',list(DEPARTMENT_CODES))])
        self.assertEqual(set(defs.mapped('code')), DEPARTMENT_CODES)
        viewer = new_test_user(self.env, login='dep_kpi_viewer', groups='base.group_user,mgmtsystem.group_mgmtsystem_viewer', company_id=self.env.company.id)
        r = self._review('finance', viewer)
        r.action_calculate()
        self.assertTrue(all(x.status=='restricted' and x.value_display=='—' for x in r.line_ids.filtered(lambda x:x.code in DEPARTMENT_CODES)))
        with self.assertRaises(AccessError):
            MetricEngine(r).compute('FIN09')
        self.env.company.dmc_sector_construction = False
        r = self._review('construction')
        with self.assertRaises(SourceUnavailable):
            MetricEngine(r).compute('CON03')
        r.action_calculate()
        self.assertEqual(r.line_ids.filtered(lambda x:x.code=='CON03').status,'blocked')

    def test_sales_quote_expiry_native_dashboard_company_and_drillthrough(self):
        d = fields.Date.context_today(self.env['sale.order'])
        manager = new_test_user(self.env, login='dep_kpi_sales', groups='base.group_user,mgmtsystem.group_mgmtsystem_viewer,sales_team.group_sale_manager', company_id=self.env.company.id)
        r = self._review('sales', manager)
        e = MetricEngine(r)
        baseline = e.compute('SAL07')
        partner = self.env['res.partner'].create({'name':'QA Sales KPI'})
        orders = self.env['sale.order'].create([
            {'partner_id':partner.id,'validity_date':d-timedelta(days=1)},
            {'partner_id':partner.id,'validity_date':d+timedelta(days=1)}
        ])
        other = self.env['res.company'].create({'name':'QA KPI other company'})
        self.env['sale.order'].with_company(other).create({'partner_id':partner.id,'company_id':other.id,'validity_date':d-timedelta(days=1)})
        r.action_calculate()
        line = r.line_ids.filtered(lambda x:x.code=='SAL07')
        self.assertEqual(line.status,'measured')
        self.assertEqual(line.value,baseline[0]+1)
        self.assertEqual(line.sample_count,baseline[1]+2)
        action = line.action_open_source()
        self.assertEqual(action['res_model'],'sale.order')
        visible = self.env['sale.order'].with_user(manager).search(action['domain'])
        self.assertIn(orders[0],visible)
        self.assertNotIn(orders[1],visible)
        self.assertTrue(all(o.company_id==self.env.company for o in visible))

    def test_inventory_scheduled_unapplied_and_zero(self):
        wh = self.env['stock.warehouse'].search([('company_id','=',self.env.company.id)],limit=1)
        qmodel = self.env['stock.quant'].with_context(inventory_mode=True)
        d = fields.Date.context_today(qmodel)
        r = self._review('inventory')
        e = MetricEngine(r)
        before_late = e.compute('INV08')
        before_pending = e.compute('INV09')
        p = self.env['product.product'].create({'name':'QA scheduled count', 'is_storable':True})
        qmodel._update_available_quantity(p,wh.lot_stock_id,10)
        q = qmodel.search([('product_id','=',p.id),('location_id','=',wh.lot_stock_id.id)],limit=1)
        q.inventory_date = d-timedelta(days=1)
        self.assertEqual(e.compute('INV08'),(before_late[0]+1,before_late[1]+1))
        q.inventory_quantity = 10
        self.assertEqual(e.compute('INV09'),(before_pending[0]+1,before_pending[1]+1))
        r.action_calculate()
        line = r.line_ids.filtered(lambda x:x.code=='INV09')
        self.assertIn(q,self.env['stock.quant'].search(line.action_open_source()['domain']))
        q.inventory_date = d+timedelta(days=1)
        r.action_calculate()
        line = r.line_ids.filtered(lambda x:x.code=='INV08')
        self.assertEqual(line.value,before_late[0])
        self.assertGreater(line.sample_count,0)
        self.assertNotEqual(line.value_display,'—')

    def test_purchase_native_confirmation_and_acknowledgment(self):
        r = self._review('purchase')
        e = MetricEngine(r)
        old = e.compute('PUR09')
        c = self.env.company
        vendor = self.env['res.partner'].create({'name':'QA Procurement KPI'})
        product = self.env['product.product'].create({'name':'QA purchase lead time','is_storable':True,'purchase_ok':True})
        po = self.env['purchase.order'].create({'partner_id':vendor.id,'company_id':c.id,'order_line':[
            fields.Command.create({'product_id':product.id,'name':'QA','product_qty':1,'product_uom_id':product.uom_id.id,'price_unit':10,'date_planned':fields.Datetime.now()})]})
        po.button_confirm()
        if po.state == 'to approve':
            po.button_approve(force=True)
        self.assertEqual(po.state,'purchase')
        value, n = e.compute('PUR09')
        self.assertEqual(n,(old[1] if old else 0)+1)
        self.assertGreater(value,0)
        self.assertGreaterEqual(e.compute('PUR07')[0],0)
        po.acknowledged = True
        new, n2 = e.compute('PUR09')
        self.assertEqual(n,n2)
        self.assertAlmostEqual(new,value-100/n)
        r.action_calculate()
        self.assertEqual(r.line_ids.filtered(lambda x:x.code=='PUR07').action_open_source()['res_model'],'purchase.order')

    def test_aging_bucket_boundaries_and_payment_exposure(self):
        c = self.env.company
        d = fields.Date.context_today(self.env['account.move.line'])
        r = self._review('collections')
        e = MetricEngine(r)
        codes = ['COL10','COL11','COL12','COL13']
        before = {k:e.compute(k)[0] for k in codes}
        ac = self.env['account.account']
        rec = ac.create({'name':'QA Bucket AR','code':'998936','account_type':'asset_receivable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        eq = ac.create({'name':'QA Bucket Equity','code':'998937','account_type':'equity','company_ids':[fields.Command.set(c.ids)]})
        journal = self.env['account.journal'].create({'name':'QA Aging Buckets','code':'QABKT','type':'general','company_id':c.id})
        partner = self.env['res.partner'].create({'name':'QA Aging Partner'})
        for i, days in enumerate([0,1,30,31,60,61,90,91],1):
            self.env['account.move'].create({'journal_id':journal.id,'company_id':c.id,'date':d-timedelta(days=100),
                'line_ids':[fields.Command.create({'name':'QA AR','partner_id':partner.id,'account_id':rec.id,'debit':i*10,'date_maturity':d-timedelta(days=days)}),
                            fields.Command.create({'name':'QA Equity','account_id':eq.id,'credit':i*10})]}).action_post()
        r.action_calculate()
        self.assertEqual([r.line_ids.filtered(lambda x:x.code==k).value-before[k] for k in codes],[50,90,130,80])
        for k in codes:
            line=r.line_ids.filtered(lambda x:x.code==k)
            self.assertEqual(line.status,'measured')
            self.assertEqual(line.action_open_source()['res_model'],'account.move.line')
        # Boundary buckets partition all positive overdue open balances.
        self.assertAlmostEqual(sum(e.compute(k)[0] for k in codes),e.compute('COL02')[0])

    def test_optional_project_due_cohort_and_source_roles(self):
        if 'project.task' not in self.env:
            self.skipTest('Optional Project source not installed')
        self.env.company.dmc_sector_construction=True
        project=self.env['project.project'].create({'name':'QA due KPI','company_id':self.env.company.id})
        d=fields.Datetime.now()
        r=self._review('construction')
        e=MetricEngine(r)
        before=e.compute('CON03')
        self.env['project.task'].create({'name':'QA overdue, still open','project_id':project.id,'date_deadline':d-timedelta(hours=1)})
        self.assertGreater(e.compute('CON03')[1],before[1] if before else 0)
        r.action_calculate()
        self.assertEqual(r.line_ids.filtered(lambda x:x.code=='CON03').action_open_source()['res_model'],'project.task')
        no_project=new_test_user(self.env,login='dep_kpi_no_project',groups='base.group_user,mgmtsystem.group_mgmtsystem_user_manager',company_id=self.env.company.id)
        with self.assertRaises(AccessError):
            MetricEngine(self._review('construction',no_project)).compute('CON03')

    def test_fleet_native_driver_and_service_status(self):
        c=self.env.company
        r=self._review('transport')
        e=MetricEngine(r)
        before=e.compute('TRA07')
        before_service=e.compute('TRA08')
        brand=self.env['fleet.vehicle.model.brand'].create({'name':'QA fleet brand'})
        model=self.env['fleet.vehicle.model'].create({'name':'QA fleet model','brand_id':brand.id})
        vehicle=self.env['fleet.vehicle'].create({'model_id':model.id,'company_id':c.id,'driver_id':False})
        self.assertEqual(e.compute('TRA07'),(before[0]+1,before[1]+1))
        service_type=self.env['fleet.service.type'].create({'name':'QA fleet service','category':'service'})
        service=self.env['fleet.vehicle.log.services'].create({'service_type_id':service_type.id,'vehicle_id':vehicle.id,'company_id':c.id,'state':'new'})
        self.assertEqual(e.compute('TRA08'),(before_service[0]+1,before_service[1]+1))
        service.state='done'
        self.assertEqual(e.compute('TRA08'),(before_service[0],before_service[1]+1))
        vehicle.driver_id=self.env['res.partner'].create({'name':'QA fleet driver'})
        self.assertEqual(e.compute('TRA07'),(before[0],before[1]+1))

    def test_native_stock_delivery_and_return(self):
        c=self.env.company
        wh=self.env['stock.warehouse'].search([('company_id','=',c.id)],limit=1)
        wh.out_type_id.return_picking_type_id=wh.in_type_id
        p=self.env['product.product'].create({'name':'QA logistics product','is_storable':True})
        customer=self.env['res.partner'].create({'name':'QA logistics customer'})
        dest=self.env.ref('stock.stock_location_customers')
        r=self._review('logistics')
        e=MetricEngine(r)
        start_return=e.compute('LOG07')
        self.env['stock.quant']._update_available_quantity(p,wh.lot_stock_id,10)
        picking=self.env['stock.picking'].create({'picking_type_id':wh.out_type_id.id,'location_id':wh.lot_stock_id.id,'location_dest_id':dest.id,'partner_id':customer.id})
        m=self.env['stock.move'].create({'picking_id':picking.id,'product_id':p.id,'product_uom_qty':2,'product_uom':p.uom_id.id,'location_id':wh.lot_stock_id.id,'location_dest_id':dest.id})
        picking.action_confirm()
        m.quantity=2
        m.picked=True
        picking.with_context(skip_backorder=True,cancel_backorder=True).button_validate()
        self.assertEqual(picking.state,'done')
        self.assertGreaterEqual(e.compute('LOG06')[0],0)
        wizard=self.env['stock.return.picking'].create({'picking_id':picking.id})
        wizard.product_return_moves.quantity=1
        ret=wizard._create_return()
        self.assertEqual(ret.return_id,picking)
        ret.move_ids.quantity=1
        ret.move_ids.picked=True
        ret.with_context(skip_backorder=True,cancel_backorder=True).button_validate()
        self.assertEqual(ret.state,'done')
        self.assertEqual(e.compute('LOG07'),(start_return[0]+1,start_return[1]+1))
        r.action_calculate()
        line=r.line_ids.filtered(lambda x:x.code=='LOG07')
        self.assertIn(ret,self.env['stock.picking'].search(line.action_open_source()['domain']))

    def test_financial_cash_and_payables_native_ledger(self):
        c=self.env.company
        d=fields.Date.context_today(self.env['account.move.line'])
        e=MetricEngine(self._review('finance'))
        before={k:e.compute(k)[0] for k in ('FIN08','FIN09','FIN10')}
        accounts=self.env['account.account']
        cash=accounts.create({'name':'QA cash','code':'998938','account_type':'asset_cash','company_ids':[fields.Command.set(c.ids)]})
        pay=accounts.create({'name':'QA payable','code':'998939','account_type':'liability_payable','reconcile':True,'company_ids':[fields.Command.set(c.ids)]})
        journal=self.env['account.journal'].create({'name':'QA KPI payable','code':'QAPAY','type':'general','company_id':c.id})
        supplier=self.env['res.partner'].create({'name':'QA payable supplier'})
        for days in (-1,1):
            self.env['account.move'].create({'journal_id':journal.id,'date':d,'company_id':c.id,'line_ids':[
                fields.Command.create({'name':'QA cash','account_id':cash.id,'debit':100}),
                fields.Command.create({'name':'QA payable','account_id':pay.id,'partner_id':supplier.id,'credit':100,'date_maturity':d+timedelta(days=days)})]}).action_post()
        self.assertEqual([e.compute(k)[0]-before[k] for k in ('FIN08','FIN09','FIN10')],[200,200,100])

    def test_optional_maintenance_preventive_and_corrective_native(self):
        if 'maintenance.request' not in self.env:
            self.skipTest('Optional Maintenance source not installed')
        self.env.company.dmc_sector_assets=True
        r=self._review('assets')
        e=MetricEngine(r)
        before=e.compute('AST03')
        now=fields.Datetime.now()
        d=fields.Date.context_today(self.env['maintenance.request'])
        requests=self.env['maintenance.request']
        preventive=requests.create({'name':'QA overdue preventive','company_id':self.env.company.id,'maintenance_type':'preventive','schedule_date':now-timedelta(hours=3),'schedule_end':now-timedelta(hours=2)})
        self.assertEqual(e.compute('AST03'),(before[0]+1,before[1]+1))
        corrective=requests.create({'name':'QA corrective','company_id':self.env.company.id,'maintenance_type':'corrective','request_date':d-timedelta(days=3)})
        closed=self.env['maintenance.stage'].search([('done','=',True)],limit=1)
        (preventive+corrective).write({'stage_id':closed.id})
        self.assertEqual(e.compute('AST03'),before)
        self.assertEqual(e.compute('AST04'),(50,2))
        self.assertEqual(e.compute('AST05'),(3,1))
        r.action_calculate()
        line=r.line_ids.filtered(lambda x:x.code=='AST05')
        self.assertIn(corrective,self.env['maintenance.request'].search(line.action_open_source()['domain']))

    def test_optional_manufacture_open_deadline_and_components_native(self):
        if 'mrp.production' not in self.env:
            self.skipTest('Optional Manufacturing source not installed')
        c=self.env.company
        c.dmc_sector_manufacturing=True
        r=self._review('manufacturing')
        e=MetricEngine(r)
        before=e.compute('MFG04')
        product=self.env['product.product'].create({'name':'QA manufactured item','is_storable':True})
        component=self.env['product.product'].create({'name':'QA unavailable component','is_storable':True})
        bom=self.env['mrp.bom'].create({'product_tmpl_id':product.product_tmpl_id.id,'product_qty':1,'company_id':c.id,'bom_line_ids':[
            fields.Command.create({'product_id':component.id,'product_qty':1})]})
        production=self.env['mrp.production'].create({'product_id':product.id,'product_qty':1,'bom_id':bom.id,'company_id':c.id})
        production.action_confirm()
        production.date_deadline=fields.Datetime.now()-timedelta(hours=1)
        self.assertEqual(e.compute('MFG04'),(before[0]+1,before[1]+1))
        self.assertIn(production.components_availability_state,('late','unavailable'))
        self.assertEqual(e.compute('MFG05'),(100,1))
        self.assertEqual(e.compute('MFG06'),(0,1))
        r.action_calculate()
        self.assertEqual(r.line_ids.filtered(lambda x:x.code=='MFG06').value_display,'0.00')
        self.assertIn(production,self.env['mrp.production'].search(r.line_ids.filtered(lambda x:x.code=='MFG05').action_open_source()['domain']))

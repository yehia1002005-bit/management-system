from datetime import timedelta
import base64
from odoo import fields,Command
from odoo.exceptions import AccessError,ValidationError
from odoo.tests import TransactionCase,tagged
from odoo.tests.common import new_test_user

@tagged('post_install','-at_install')
class TestGRCLogisticsSources(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c=cls.env.company
        cls.company=c
        groups='mg_logistics_core.group_logistics_manager,mg_land_transport.group_transport_manager,stock.group_stock_manager,fleet.fleet_group_manager,sales_team.group_sale_manager,account.group_account_manager,account.group_account_readonly,equipment_operations_management.group_manager,mgmtsystem.group_mgmtsystem_user'
        cls.operator=new_test_user(cls.env,login='grc_logistics_source_maker',groups=groups,company_id=c.id,company_ids=[Command.set(c.ids)])
        cls.reviewer=new_test_user(cls.env,login='grc_logistics_source_reviewer',groups=groups+',mgmtsystem.group_mgmtsystem_user_manager',company_id=c.id,company_ids=[Command.set(c.ids)])
        cls.origin,cls.dest=cls.env['mg.location'].create([{'name':'GRC Sea Origin','code':'GRC-SEA-A','kind':'port','country_id':cls.env.ref('base.ye').id},{'name':'GRC Sea Destination','code':'GRC-SEA-B','kind':'port','country_id':cls.env.ref('base.ye').id}])
        cls.partner=cls.env['res.partner'].create({'name':'GRC logistics QA','street':'QA address'})
        cls.product=cls.env['product.product'].create({'name':'GRC logistics QA product','is_storable':True,'list_price':250})
        cls.uom=cls.product.uom_id
        cls.date=fields.Date.context_today(cls.env['dmc.trade.kpi.evidence'])
        cls.now=fields.Datetime.now()
        cls.cat=cls.env['mg.driver.license.category'].create({'name':'GRC Heavy','code':'GRC-H'})
        cls.route=cls.env['mg.transport.route'].create({'name':'GRC route','origin_id':cls.origin.id,'destination_id':cls.dest.id,'distance_km':200,'required_license_category_id':cls.cat.id})
        cls.driver=cls.env['mg.transport.driver'].create({'partner_id':cls.env['res.partner'].create({'name':'GRC QA driver'}).id,'license_number':'GRC-QA','license_expiry':cls.date+timedelta(days=90),'available':True,'license_category_ids':[Command.set(cls.cat.ids)]})
        brand=cls.env['fleet.vehicle.model.brand'].create({'name':'GRC QA truck'})
        model=cls.env['fleet.vehicle.model'].create({'name':'GRC QA truck','brand_id':brand.id})
        cls.vehicle=cls.env['fleet.vehicle'].create({'model_id':model.id,'company_id':c.id,'mg_readiness':'ready','mg_max_weight_kg':5000,'mg_max_volume_m3':50,'mg_permit_expiry':cls.date+timedelta(days=90)})
        cls.policy=cls.env['mg.approval.policy'].create({'name':'GRC QA transport approval','company_id':c.id,'model_id':cls.env['ir.model']._get_id('mg.transport.order'),'minimum_amount':0,'approver_ids':[Command.set(cls.reviewer.ids)],'quorum':1})
    def _evidence(self,code):
        return self.env['dmc.trade.kpi.evidence'].with_user(self.operator).create({'company_id':self.company.id,'definition_id':self.env.ref('dmc_trade_quality.kpi_'+code.lower()).id,'date_from':self.date,'date_to':self.date,'operational_native':True,'source_reference':'QA source only','policy_note':'QA source and scope','evidence_file':base64.b64encode(b'QA not production evidence')})
    def _complete(self,source):
        source.action_submit();source.with_user(self.reviewer).action_approve()
        return source.result
    def test_sea_time_actual_leg(self):
        ship=self.env['mg.shipment'].with_user(self.operator).create({'partner_id':self.partner.id,'origin_id':self.origin.id,'destination_id':self.dest.id,'line_ids':[Command.create({'name':'QA cargo','product_id':self.product.id,'quantity':10,'uom_id':self.uom.id,'gross_weight':1000,'volume':10})],'leg_ids':[Command.create({'name':'QA sea leg','mode':'sea','origin_id':self.origin.id,'destination_id':self.dest.id,'actual_start':self.now-timedelta(days=2),'actual_end':self.now-timedelta(minutes=1)})]})
        ship.action_plan();ship.action_start();ship.action_deliver()
        source=self._evidence('LOG04')
        self.assertAlmostEqual(self._complete(source),2-1/1440,places=5)
        self.assertEqual(source.sample_count,1)
        self.assertEqual(self._control('shipment_execution_integrity')[3],[])
    def _prepare_transport(self,basis,from_sale=False,shipment=None,damaged=0):
        if from_sale:
            sale=self.env['sale.order'].create({'partner_id':self.partner.id,'commitment_date':self.now+timedelta(hours=1),'order_line':[Command.create({'product_id':self.product.id,'product_uom_qty':10})]})
            sale.action_confirm()
            order=self.env['mg.transport.order'].with_user(self.operator)._mg_create_from_sale(sale.with_user(self.operator),self.route)
            order.write({'amount':1000,'line_ids':[Command.create({'name':'QA cargo','product_id':self.product.id,'quantity':10,'uom_id':self.uom.id,'unit_weight_kg':100,'unit_volume_m3':2})]})
        else:
            order=self.env['mg.transport.order'].with_user(self.operator).create({'partner_id':self.partner.id,'route_id':self.route.id,'shipment_id':shipment.id if shipment else False,'amount':1000,'line_ids':[Command.create({'name':'QA cargo','product_id':self.product.id,'quantity':10,'uom_id':self.uom.id,'unit_weight_kg':100,'unit_volume_m3':2})]})
        order.action_submit();order.with_user(self.reviewer).action_approve()
        plan=self.now+timedelta(days=1)
        trip=self.env['mg.transport.trip'].with_user(self.operator).create({'route_id':self.route.id,'vehicle_id':self.vehicle.id,'driver_id':self.driver.id,'planned_start':plan,'planned_end':plan+timedelta(hours=8),'dmc_cost_basis':basis,'dmc_cost_basis_ref':'QA policy','load_ids':[Command.create({'order_line_id':order.line_ids.id,'quantity':10})],'stop_ids':[Command.create({'kind':'load','location_id':self.origin.id}),Command.create({'kind':'unload','location_id':self.dest.id})]})
        trip.action_assign();trip.action_start()
        pod=self.env['mg.transport.pod'].with_user(self.operator).create({'trip_id':trip.id,'load_id':trip.load_ids.id,'recipient_name':'QA recipient','delivered_quantity':10,'damaged_quantity':damaged})
        self.env['ir.attachment'].create({'name':'qa-proof.txt','res_model':'mg.transport.pod','res_id':pod.id,'datas':base64.b64encode(b'QA synthetic signed receipt'),'public':False})
        trip.action_delivered()
        return order,trip
    def _close(self,order,trip,cost=100):
        acc=self.env['account.account']
        expense=acc.create({'name':'QA freight expense','code':'GRC910','account_type':'expense','company_ids':[Command.set(self.company.ids)]})
        equity=acc.create({'name':'QA equity','code':'GRC911','account_type':'equity','company_ids':[Command.set(self.company.ids)]})
        revenue=acc.create({'name':'QA freight income','code':'GRC912','account_type':'income','company_ids':[Command.set(self.company.ids)]})
        jr=self.env['account.journal'].create({'name':'GRC freight journal','code':'GRCF','type':'general','company_id':self.company.id})
        inv=self.env['account.move'].create({'move_type':'out_invoice','partner_id':self.partner.id,'invoice_date':self.date,'mg_trip_id':trip.id,'invoice_line_ids':[Command.create({'name':'QA freight income','quantity':1,'price_unit':200,'account_id':revenue.id})]})
        inv.action_post()
        move=self.env['account.move'].create({'journal_id':jr.id,'date':self.date,'mg_trip_id':trip.id,'line_ids':[Command.create({'name':'QA freight expense','debit':cost,'account_id':expense.id}),Command.create({'name':'QA equity','credit':cost,'account_id':equity.id})]})
        move.action_post()
        order.with_user(self.operator).invoice_id=inv.id
        trip.with_user(self.operator).settlement_move_id=move.id
        trip.with_user(self.operator).action_close()
        self.assertEqual(trip.state,'closed')
    def test_ton_cost_only_posted_trip_expense(self):
        order,trip=self._prepare_transport('weight');self._close(order,trip,cost=100)
        self.assertAlmostEqual(self._complete(self._evidence('TRA05')),100,places=4)
        self.assertEqual(self._control('trip_financial_integrity')[3],[])
        self.assertEqual(self._control('trip_delivery_integrity')[3],[])
        with self.assertRaises(ValidationError):self._evidence('TRA06').action_submit()
    def test_volume_cost_only_correct_basis(self):
        order,trip=self._prepare_transport('volume');self._close(order,trip,cost=100)
        self.assertAlmostEqual(self._complete(self._evidence('TRA06')),5,places=4)
    def test_customer_otif_documented_pod(self):
        order,trip=self._prepare_transport('weight',from_sale=True)
        self.assertEqual(self._complete(self._evidence('SAL05')),100)
        self.assertEqual(order.mg_sale_order_id.state,'sale')


    def test_availability_complete_for_native_linked_fleet(self):
        loc=self.env['equipment.operation.location'].create({'name':'GRC dispatch site','code':'GRC-OPS'})
        cat=self.env['maintenance.equipment.category'].create({'name':'GRC fleet equipment','company_id':self.company.id})
        eq=self.env['maintenance.equipment'].with_user(self.operator).create({'name':'GRC vehicle equipment','operation_code':'GRC-V1','operation_enabled':True,'operation_location_id':loc.id,'category_id':cat.id,'company_id':self.company.id,'operation_vehicle_id':self.vehicle.id})
        source=self._evidence('TRA04')
        with self.assertRaises(ValidationError):source.action_submit()
        cap=self.env['equipment.operation.capacity'].with_user(self.operator).create({'equipment_id':eq.id,'location_id':loc.id,'date':self.date,'planned_hours':8,'available_hours':4})
        cap.action_approve()
        self.assertEqual(self._complete(source),0)
        self.assertEqual(source.denominator,4)
        self.assertEqual(source.sample_count,1)

    def test_port_dwell_evidence_tied_to_native_trip(self):
        ship=self.env['mg.shipment'].with_user(self.operator).create({'partner_id':self.partner.id,'origin_id':self.dest.id,'destination_id':self.origin.id,'line_ids':[Command.create({'name':'QA cargo','product_id':self.product.id,'quantity':10,'uom_id':self.uom.id,'gross_weight':1000,'volume':10})],'leg_ids':[Command.create({'name':'QA sea leg','mode':'sea','origin_id':self.dest.id,'destination_id':self.origin.id,'actual_start':self.now-timedelta(days=2),'actual_end':self.now-timedelta(hours=2)})]})
        ship.action_plan();ship.action_start()
        order,trip=self._prepare_transport('weight',shipment=ship)
        proof=self.env['ir.attachment'].create({'name':'qa-gate.txt','res_model':'mg.shipment','res_id':ship.id,'datas':base64.b64encode(b'QA gate evidence only'),'public':False})
        event=self.env['mg.shipment.event'].with_user(self.operator).create({'shipment_id':ship.id,'name':'QA port exit','occurred_at':trip.actual_end,'location_id':self.origin.id,'external_reference':'QA-GATE-001','dmc_gate_exit':True,'dmc_gate_trip_id':trip.id,'dmc_gate_proof_id':proof.id})
        self.assertTrue(event.dmc_gate_exit)
        result=self._complete(self._evidence('LOG05'))
        self.assertGreaterEqual(result,2)
        self.assertLess(result,2.1)


    def _control(self,rule):
        from odoo.addons.dmc_trade_quality.models.financial_audit import ControlEngine
        engine=object.__new__(ControlEngine)
        engine.env=self.env(user=self.operator.id)
        engine.company=self.company
        engine.rule=rule
        engine.first=self.date
        engine.last=self.date
        engine.today=self.date
        return engine.execute()

    def test_damaged_native_pod_is_audit_signal(self):
        order,trip=self._prepare_transport('weight',damaged=2)
        model,scope,count,signals=self._control('trip_delivery_integrity')
        self.assertEqual(model,'mg.transport.trip')
        self.assertGreaterEqual(count,1)
        self.assertIn(trip.id,[line['record_id'] for line in signals])
        self.assertEqual(trip.state,'delivered')

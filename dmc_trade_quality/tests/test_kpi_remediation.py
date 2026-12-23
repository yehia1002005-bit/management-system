from unittest.mock import Mock, patch
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user
from ..models.performance import MetricEngine

@tagged('post_install', '-at_install')
class TestKPIRemediation(TransactionCase):
    def test_independent_population(self):
        review=self.env['dmc.trade.kpi.review'].create({})
        engine=MetricEngine(review)
        model=Mock()
        model.search_count.side_effect=[3,0]
        with patch.object(engine,'model', return_value=model):
            result=engine.population_count('dmc.audit.risk',[('state','=','approved')],[('residual_score','>=',15)])
        self.assertEqual(result,(0,3))
        self.assertEqual(model.search_count.call_args_list[0].args[0],[('state','=','approved')])
        self.assertEqual(model.search_count.call_args_list[1].args[0],[('state','=','approved'),('residual_score','>=',15)])
        model.search_count.side_effect=[5,2]
        with patch.object(engine,'model', return_value=model):
            self.assertEqual(engine.population_count('dmc.audit.risk',[],[('residual_score','>=',15)],True),(40,5))

    def test_dashboard_result_tamper_and_no_population(self):
        viewer=new_test_user(self.env,login='dmc_kpi_remediation_viewer',groups='base.group_user,mgmtsystem.group_mgmtsystem_viewer',company_id=self.env.company.id)
        m=self.env['dmc.trade.kpi.review'].with_user(viewer)
        with self.assertRaises(AccessError):
            m.create({'line_ids':[(0,0,{'value':42})]})
        review=m.create({'department_scope':'quality'})
        with patch.object(MetricEngine,'compute',return_value=(0,0)):
            review.action_calculate()
        result=review.line_ids.filtered(lambda r:r.code=='QMS03')
        self.assertEqual(result.value_display,'—')
        with self.assertRaises(AccessError):
            result.write({'value':42})
        with self.assertRaises(AccessError):
            self.env['dmc.trade.kpi.result'].with_user(viewer).create({'review_id':review.id,'definition_id':result.definition_id.id,'value':42})
        with patch.object(MetricEngine,'compute',return_value=(0,3)):
            review.action_calculate()
        result=review.line_ids.filtered(lambda r:r.code=='QMS03')
        self.assertEqual(result.value_display,'0.00')
        self.assertEqual(result.sample_count,3)

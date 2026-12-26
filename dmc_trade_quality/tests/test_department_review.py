from datetime import timedelta
import base64
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from ..models.performance import MetricEngine


@tagged('post_install', '-at_install')
class TestDepartmentReviewCoverage(TransactionCase):
    def test_company_policy_and_independent_process_review(self):
        company = self.env.company
        company.write({'dmc_require_process_review': True, 'dmc_sector_construction': True})
        group = 'base.group_user,mgmtsystem.group_mgmtsystem_manager'
        author = new_test_user(self.env, login='process_review_author', groups=group, company_id=company.id)
        reviewer = new_test_user(self.env, login='process_review_reviewer', groups=group, company_id=company.id)
        today = fields.Date.context_today(self.env['mgmtsystem.review'])
        model = self.env['mgmtsystem.review'].with_user(author)
        vals = dict(name='QA process coverage', date=fields.Datetime.now(), company_id=company.id,
                    dmc_managed=True, dmc_period_from=today-timedelta(days=7), dmc_period_to=today,
                    dmc_reviewer_id=reviewer.id, user_ids=[fields.Command.set([author.id, reviewer.id])],
                    dmc_input_notes='QA only', dmc_board_ref='QA minutes',
                    dmc_board_file=base64.b64encode(b'QA only'), conclusion='QA evidence',
                    dmc_unscheduled_reason='QA test')
        vals.update({name: 'QA structured evidence' for name in model._structured_inputs})
        review = model.create(vals)
        self.assertTrue(review.dmc_process_review_required)
        review.action_dmc_snapshot()
        decisions = self.env['mgmtsystem.review.line'].with_user(author)
        no_action = decisions.create(dict(name='QA decision', review_id=review.id, company_id=company.id,
                                          decision='QA reason', dmc_decision_kind='no_action'))
        with self.assertRaises(ValidationError):
            review.action_dmc_submit()
        review.action_dmc_initialize_process_review()
        expected = review._expected_review_processes()
        self.assertEqual(review.dmc_process_review_ids.process_id, expected)
        self.assertIn('HRM', expected.mapped('code'))
        self.assertIn('CON', expected.mapped('code'))
        count = len(expected)
        wizard = self.env["dmc.trade.kpi.review"].with_user(author).create({"company_id":company.id,"date_from":today-timedelta(days=7),"date_to":today})
        self.assertEqual(MetricEngine(wizard).compute("GRC18"), (count,count))
        review.action_dmc_initialize_process_review()
        self.assertEqual(review.dmc_process_review_count, count)
        hr = review.dmc_process_review_ids.filtered(lambda line: line.process_code == 'HRM')
        with self.assertRaises(AccessError):
            hr.unlink()
        with self.assertRaises(AccessError):
            hr.with_user(reviewer).write({'status': 'satisfactory'})
        with self.assertRaises(AccessError):
            review.write({'dmc_process_review_required': False})
        hr.write({'status':'data_gap', 'owner_id':author.id, 'summary':'QA gap', 'evidence_ref':'QA aggregate ref',
                  'decision_id':no_action.id})
        with self.assertRaises(ValidationError):
            hr._validate_disposition()
        native = self.env['mgmtsystem.action'].with_user(author).create(dict(
            name='QA remediation', company_id=company.id, user_id=author.id, date_deadline=today+timedelta(days=3),
            type_action='correction'))
        action_decision = decisions.create(dict(name='QA HR action', review_id=review.id, company_id=company.id,
                                                decision='QA fix missing evidence', dmc_decision_kind='action',
                                                action_id=native.id))
        hr.write({'decision_id':action_decision.id})
        hr._validate_disposition()
        for line in review.dmc_process_review_ids - hr:
            decision = decisions.create(dict(name='QA '+line.process_code, review_id=review.id,
                                              company_id=company.id, decision='QA only',
                                              dmc_decision_kind='no_action'))
            line.write({'owner_id':author.id, 'summary':'QA only; synthetic process status',
                        'evidence_ref':'QA record '+line.process_code, 'status':'satisfactory', 'decision_id':decision.id})
        review.action_dmc_submit()
        with self.assertRaises(AccessError):
            hr.write({'summary':'post-submit tamper'})
        review.with_user(reviewer).button_close()
        self.assertEqual(review.dmc_stage, 'issued')
        self.assertEqual(review.dmc_process_review_completed, count)
        self.assertEqual(MetricEngine(wizard).compute("GRC18"), (0,0))
        metric, sample = MetricEngine(wizard).compute("GRC19")
        self.assertEqual(sample,count)
        self.assertAlmostEqual(metric,100/count)
        other_company = self.env['res.company'].create({'name':'QA separate process scope'})
        outsider = new_test_user(self.env, login='process_review_other_company', groups=group,
                                 company_id=other_company.id)
        self.assertFalse(self.env['dmc.review.process.coverage'].with_user(outsider).search([('review_id','=',review.id)]))
        with self.assertRaises(AccessError):
            hr.with_user(outsider).read(['summary'])

    def test_approved_erm_incident_counts_and_source_permissions(self):
        company = self.env.company
        officer = new_test_user(self.env, login='process_review_risk_officer',
            groups='base.group_user,dmc_trade_quality.group_dmc_risk_officer', company_id=company.id)
        reviewer = new_test_user(self.env, login='process_review_risk_reviewer',
            groups='base.group_user,dmc_trade_quality.group_dmc_risk_reviewer', company_id=company.id)
        viewer = new_test_user(self.env, login='process_review_risk_viewer',
            groups='base.group_user,mgmtsystem.group_mgmtsystem_viewer', company_id=company.id)
        today = fields.Date.context_today(self.env['dmc.erm.incident'])
        incidents = self.env['dmc.erm.incident'].with_user(officer)
        common = dict(company_id=company.id, owner_id=officer.id, category='safety', severity='low',
                      description='QA only', containment='QA only', root_cause='QA only',
                      evidence_ref='QA only', incident_date=today)
        for kind in ('incident','near_miss'):
            record = incidents.create(dict(common, name='QA '+kind, incident_type=kind))
            record.action_submit()
            record.with_user(reviewer).action_approve()
        wizard = self.env['dmc.trade.kpi.review'].with_user(reviewer).create(
            dict(company_id=company.id,date_from=today,date_to=today))
        self.assertEqual(MetricEngine(wizard).compute('GRC24'),(1,2))
        self.assertEqual(MetricEngine(wizard).compute('GRC25'),(0,0))
        denied = self.env['dmc.trade.kpi.review'].with_user(viewer).create(
            dict(company_id=company.id,date_from=today,date_to=today))
        with self.assertRaises(AccessError):
            MetricEngine(denied).compute('GRC24')

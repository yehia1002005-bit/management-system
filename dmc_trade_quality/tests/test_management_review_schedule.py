from datetime import timedelta
import base64
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install','-at_install')
class TestReviewScheduleAndAction(TransactionCase):
    def test_schedule_revision_and_structured_input_guards(self):
        company=self.env.company
        group='base.group_user,mgmtsystem.group_mgmtsystem_manager'
        author=new_test_user(self.env,login='qa_review_schedule_author112',groups=group,company_id=company.id)
        reviewer=new_test_user(self.env,login='qa_review_schedule_reviewer112',groups=group,company_id=company.id)
        today=fields.Date.context_today(self.env['mgmtsystem.review'])
        plan=self.env['dmc.management.review.schedule'].with_user(author).create({
            'name':'QA planned review','company_id':company.id,'period_from':today-timedelta(days=30),'period_to':today,
            'planned_date':today,'frequency':'monthly','owner_id':author.id,'agenda':'QA agenda'})
        action=plan.action_create_review()
        review=self.env['mgmtsystem.review'].with_user(author).browse(action['res_id'])
        self.assertEqual(review.dmc_schedule_id,plan)
        self.assertEqual(review.dmc_agenda,'QA agenda')
        with self.assertRaises(AccessError):plan.action_create_review()
        with self.assertRaises(AccessError):review.with_user(author).copy({'name':'QA duplicate','dmc_schedule_id':plan.id})
        review.write({'dmc_reviewer_id':reviewer.id,'user_ids':[fields.Command.set([author.id,reviewer.id])],
            'dmc_input_notes':'QA synthetic','dmc_board_ref':'QA minutes','dmc_board_file':base64.b64encode(b'QA only'),
            'conclusion':'QA conclusion'})
        review.action_dmc_snapshot()
        line=self.env['mgmtsystem.review.line'].with_user(author).create({'name':'QA no action','review_id':review.id,
            'company_id':company.id,'decision':'QA no further action','dmc_decision_kind':'no_action'})
        with self.assertRaises(ValidationError):review.action_dmc_submit()
        review.write({name:'QA structured evidence' for name in review._structured_inputs})
        review.action_dmc_submit();review.with_user(reviewer).button_close()
        self.assertEqual(plan.status,'issued')
        revised=review.action_dmc_revision()
        replacement=self.env['mgmtsystem.review'].with_user(author).browse(revised['res_id'])
        self.assertEqual(replacement.dmc_supersedes_id,review)
        self.assertEqual(replacement.dmc_stage,'draft')
        self.assertFalse(replacement.dmc_snapshot_ids)
        self.assertEqual(review.dmc_stage,'issued')
        with self.assertRaises(ValidationError):review.action_dmc_revision()
        with self.assertRaises(AccessError):review.write({'dmc_revision_reason':'tamper'})

    def test_linked_action_cannot_be_changed_or_closed_without_independent_evidence(self):
        company=self.env.company
        group='base.group_user,mgmtsystem.group_mgmtsystem_manager'
        author=new_test_user(self.env,login='qa_review_action_author112',groups=group,company_id=company.id)
        reviewer=new_test_user(self.env,login='qa_review_action_reviewer112',groups=group,company_id=company.id)
        today=fields.Date.context_today(self.env['mgmtsystem.review'])
        model=self.env['mgmtsystem.review'].with_user(author)
        vals={'name':'QA review action','date':fields.Datetime.now(),'company_id':company.id,'dmc_managed':True,
            'dmc_period_from':today.replace(day=1),'dmc_period_to':today,'dmc_reviewer_id':reviewer.id,
            'user_ids':[fields.Command.set([author.id,reviewer.id])],'dmc_input_notes':'QA synthetic',
            'dmc_board_ref':'QA minutes','dmc_board_file':base64.b64encode(b'QA only'),'conclusion':'QA conclusion',
            'dmc_unscheduled_reason':'QA test'}
        vals.update({name:'QA structured evidence' for name in model._structured_inputs})
        review=model.create(vals)
        # Native action record; test-only users with no external email address.
        native=self.env['mgmtsystem.action'].with_user(author).create({'name':'QA corrective decision',
            'company_id':company.id,'user_id':author.id,'date_deadline':today+timedelta(days=3),
            'type_action':'correction'})
        self.env['mgmtsystem.review.line'].with_user(author).create({'name':'QA correction','review_id':review.id,
            'company_id':company.id,'decision':'QA implementation','dmc_decision_kind':'action','action_id':native.id})
        review.action_dmc_snapshot();review.action_dmc_submit()
        with self.assertRaises(AccessError):native.write({'date_deadline':today+timedelta(days=90)})
        with self.assertRaises(AccessError):native.unlink()
        review.with_user(reviewer).button_close()
        with self.assertRaises(AccessError):native.write({'stage_id':self.env.ref('mgmtsystem_action.stage_close').id})
        with self.assertRaises(ValidationError):native.with_user(reviewer).action_dmc_verify_review()
        native.write({'dmc_review_evidence_ref':'QA only','dmc_review_evidence_file':base64.b64encode(b'QA only'),
                      'dmc_review_effectiveness_note':'QA evidence reviewed'})
        with self.assertRaises(AccessError):native.action_dmc_verify_review()
        native.with_user(reviewer).action_dmc_verify_review()
        self.assertTrue(native.stage_id.is_ending)
        self.assertEqual(native.dmc_review_verified_by,reviewer)
        with self.assertRaises(AccessError):native.write({'dmc_review_effectiveness_note':'tamper'})

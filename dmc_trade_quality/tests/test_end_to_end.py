"""Synthetic, isolated GRC acceptance scenario; no production data."""
import base64
import logging
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

_logger = logging.getLogger(__name__)

@tagged('post_install', '-at_install', 'dmc_end_to_end')
class TestIntegratedGovernanceCycle(TransactionCase):
    def mark(self, step, **data):
        _logger.info("GRC-E2E PASS %s %s", step, data)

    def deny(self, errors, operation):
        with self.assertRaises(errors), self.env.cr.savepoint():
            operation()

    def test_end_to_end_procurement_quality_to_board(self):
        e=self.env; c=e.company; today=fields.Date.context_today(e['mgmtsystem.review'])
        due=today+timedelta(days=15)
        evidence=base64.b64encode(b'Isolated synthetic QA evidence; not company records')
        def user(login,groups):
            return new_test_user(e,login='e2e_'+login,groups='base.group_user,'+groups,company_id=c.id,lang='ar_001',tz='Asia/Aden')
        maker=user('maker','mgmtsystem.group_mgmtsystem_user,stock.group_stock_user,purchase.group_purchase_user')
        quality=user('quality','mgmtsystem.group_mgmtsystem_user_manager,stock.group_stock_manager,purchase.group_purchase_manager')
        verifier=user('verifier','mgmtsystem.group_mgmtsystem_user_manager,stock.group_stock_manager')
        auditor=user('auditor','mgmtsystem.group_mgmtsystem_auditor,stock.group_stock_user,purchase.group_purchase_manager')
        audit_reviewer=user('audit_reviewer','mgmtsystem.group_mgmtsystem_user_manager,mgmtsystem.group_mgmtsystem_auditor,stock.group_stock_manager')
        fin_groups='account.group_account_manager,mgmtsystem.group_mgmtsystem_user_manager'
        fin=user('fin',fin_groups); fin_reviewer=user('fin_reviewer',fin_groups)
        board=user('board','mgmtsystem.group_mgmtsystem_manager,account.group_account_manager')
        policy_maker=user('policy','mgmtsystem.group_mgmtsystem_manager,stock.group_stock_manager,base.group_system')
        outsider=user('outsider','mgmtsystem.group_mgmtsystem_viewer')
        supplier=e['res.partner'].create({'name':'مورد اختبار دورة الإدارة'})
        item=e['product.product'].create({'name':'صنف اختبار دورة الإدارة','is_storable':True,'dmc_trade_material':'steel'})
        wh=e['stock.warehouse'].search([('company_id','=',c.id)],limit=1)
        self.assertTrue(wh)
        # 1 procurement: qualification required; standard PO and receipt.
        c.with_user(policy_maker).write({'dmc_quality_require_qualification':True})
        po=e['purchase.order'].create({'partner_id':supplier.id,'company_id':c.id,'order_line':[fields.Command.create({'product_id':item.id,'name':item.name,'product_qty':10,'product_uom_id':item.uom_id.id,'price_unit':100,'date_planned':fields.Datetime.now()})]})
        self.deny(ValidationError,po.button_confirm)
        qual=e['dmc.quality.supplier.qualification'].with_user(maker).create({'name':'تأهيل مورد الاختبار','company_id':c.id,'partner_id':supplier.id,'product_id':item.id,'valid_from':today-timedelta(days=1),'valid_until':due,'assessment':'تحقق مستقل من وثائق الاختبار','evidence':evidence})
        self.deny(AccessError,qual.action_approve)
        qual.with_user(quality).action_approve()
        po.button_confirm()
        self.assertEqual(po.state,'purchase')
        picking=po.picking_ids.filtered(lambda p:p.picking_type_code=='incoming')
        self.assertEqual(len(picking),1)
        move=picking.move_ids.filtered(lambda m:m.product_id==item)
        self.assertEqual(len(move),1)
        ml=move.move_line_ids[:1] or e['stock.move.line'].create({'picking_id':picking.id,'move_id':move.id,'product_id':item.id,'product_uom_id':item.uom_id.id,'quantity':10,'location_id':picking.location_id.id,'location_dest_id':picking.location_dest_id.id})
        ml.quantity=10
        policy=e['dmc.quality.policy'].with_user(policy_maker).create({'name':'سياسة استلام الاختبار','company_id':c.id,'operation':'incoming','product_id':item.id,'reason':'فحص إلزامي وفق مواصفة الاختبار'})
        policy_reviewer=user('policy_reviewer','mgmtsystem.group_mgmtsystem_manager,stock.group_stock_manager')
        self.deny(AccessError,policy.with_user(quality).action_approve)
        policy.with_user(policy_reviewer).action_approve()
        self.deny(ValidationError,picking._dmc_check_quality_gate)
        self.mark('01_PURCHASE_QUALIFICATION',po=po.name,picking=picking.name,quantity=10)
        # 2 failed inspection, native NC, complete corrective action and independent effective reinspection.
        def inspection(failed):
            ins=e['dmc.trade.quality.inspection'].with_user(maker).create({'company_id':c.id,'partner_id':supplier.id,'picking_id':picking.id,'move_line_id':ml.id,'product_id':item.id,'material':'steel','phase':'receipt','template_id':e.ref('dmc_trade_quality.template_steel_receipt').id})
            ins.action_load_template();ins.line_ids.write({'result':'pass'})
            if failed:ins.line_ids[0].write({'result':'fail','note':'وثائق المورد ناقصة في الاختبار'})
            ins.action_submit();return ins
        reject=inspection(True);reject.with_user(quality).write({'rejection_reason':'نقص وثائق المورد في عينة الاختبار'});reject.with_user(quality).action_reject()
        nc=reject.nonconformity_id;self.assertEqual(nc.dmc_trade_inspection_id,reject)
        self.deny(ValidationError,picking._dmc_check_quality_gate)
        accepted=inspection(False);self.deny(AccessError,accepted.action_accept)
        accepted.with_user(quality).action_accept();picking._dmc_check_quality_gate()
        move.picked=True
        picking.button_validate()
        self.assertEqual(picking.state,'done');self.assertEqual(po.order_line.qty_received,10)
        qty=sum(e['stock.quant'].search([('product_id','=',item.id),('location_id','=',picking.location_dest_id.id)]).mapped('quantity'))
        self.assertEqual(qty,10)
        action=e['mgmtsystem.action'].with_user(maker).create({'name':'إجراء تصحيح نقص وثائق الاختبار','company_id':c.id,'user_id':maker.id,'date_deadline':due,'type_action':'correction'})
        nc.with_user(quality).write({'cause_ids':[fields.Command.set(e.ref('mgmtsystem_nonconformity.information_not_available').ids)],'severity_id':e.ref('mgmtsystem_nonconformity.nonconformity_severity_maj').id,'analysis':'تم التحقق من نقص المستند','action_comments':'استكمال وثائق المورد قبل قبول الاستلام','action_ids':[fields.Command.set(action.ids)],'evaluation_comments':'نجح الفحص البديل وأصبح الاستلام مرحلاً','dmc_capa_effectiveness':'إعادة فحص مقبولة و10 وحدات مستلمة','dmc_capa_file':evidence,'stage_id':e.ref('mgmtsystem_nonconformity.stage_open').id})
        action.with_user(maker).write({'stage_id':e.ref('mgmtsystem_action.stage_close').id})
        self.deny(AccessError,nc.with_user(quality).action_dmc_capa_close)
        nc.with_user(verifier).action_dmc_capa_close();self.assertEqual(nc.state,'done');self.assertEqual(nc.dmc_capa_reviewer_id,verifier)
        self.mark('02_QUALITY_CAPA_STOCK',inspection=accepted.id,nc=nc.ref,receipt=picking.name,quantity=qty)
        # 3 risk register with a concrete source and monitored treatment.
        process=e.ref('dmc_trade_quality.audit_process_inv')
        risk=e['dmc.audit.risk'].create({'name':'خطر سلامة الاستلام في اختبار الدورة','company_id':c.id,'process_id':process.id,'risk_event':f'الاستلام {picking.name}، الفحص المرفوض {reject.name}','owner_id':maker.id,'appetite':'قبول موثق في إطار الاختبار','inherent_likelihood':4,'inherent_impact':5,'residual_likelihood':4,'residual_impact':5,'response':'accept','response_plan':'اختبار مستقل لضابط الاستلام','review_due':due,'dmc_risk_category':'inventory','dmc_risk_evidence':f'{nc.ref} / {picking.name}','dmc_risk_indicator':'حالة الاستلام والفحص'})
        self.deny(AccessError,risk.with_user(maker).action_approve)
        risk.with_user(audit_reviewer).action_approve();self.assertEqual(risk.residual_score,20)
        self.mark('03_RISK_APPROVAL',risk=risk.id,score=risk.residual_score)
        # 4 audit charter, plan, workpaper on the actual synthetic receipt, issue finding.
        charter=e['dmc.audit.charter'].create({'name':'ميثاق الاختبار','company_id':c.id,'version':'E2E1','mandate':'اختبار المستودعات','reporting':'لجنة الاختبار','authority':'قراءة سجلات الاختبار','resources':'فريق مستقل','board_ref':'QA only','board_evidence':evidence})
        charter.with_user(audit_reviewer).action_approve()
        program=e['dmc.audit.program'].create({'name':'برنامج اختبار الدورة','company_id':c.id,'date_from':today,'date_to':due,'objective':'اختبار الرقابة على الاستلام','risk_basis':'خطر الاستلام المعتمد','exclusions':'العينة الاصطناعية فقط؛ لا لوجستيات خارجية','dmc_charter_id':charter.id,'dmc_risk_ids':[fields.Command.set(risk.ids)],'dmc_board_plan_ref':'QA test approval','dmc_board_plan_evidence':evidence,'dmc_resource_plan':'20 ساعة QA','dmc_independence':'فصل المنفذ والمدقق','dmc_staff_hours':100,'dmc_budget_ref':'QA zero external expense','dmc_competency_ref':'QA roles','dmc_competency_evidence':evidence})
        audit=e['mgmtsystem.audit'].create({'name':'تدقيق الاستلام التجريبي','company_id':c.id,'dmc_program_id':program.id,'dmc_process_id':process.id,'date':fields.Datetime.now(),'dmc_planned_end':due,'user_id':audit_reviewer.id,'auditor_user_ids':[fields.Command.set(auditor.ids)],'auditee_user_ids':[fields.Command.set(maker.ids)],'dmc_reviewer_id':audit_reviewer.id,'dmc_objective':'حماية دقة الاستلام','dmc_scope':'أمر شراء واستلام حقيقيان في قاعدة الاختبار','dmc_criteria':'ضابط INV-01','dmc_likelihood':4,'dmc_impact':5,'dmc_planned_hours':20,'dmc_independence_ref':'فصل الموظفين','dmc_conflict_check':'clear'})
        audit.action_dmc_load();program.with_user(audit_reviewer).action_approve()
        audit=audit.with_user(auditor);audit.action_dmc_start()
        # Scope narrowly: do not claim all controls were tested in this scenario.
        audit.line_ids.write({'dmc_result':'na','comments':'خارج حدود هذا السيناريو المحدد','dmc_evidence_ref':'نطاق اختبار استلام واحد'})
        wp=audit.line_ids.filtered(lambda l:l.dmc_control_code=='INV-01');self.assertEqual(len(wp),1)
        self.assertFalse(wp.dmc_analysis_rule)
        wp.write({'dmc_result':'fail','comments':f'تم رفض الفحص الأول {reject.name} لغياب وثيقة، وانتظر الاستلام حتى القبول','dmc_population':1,'dmc_sample':1,'dmc_evidence_ref':f'{po.name}/{picking.name}/{reject.name}/{nc.ref}','dmc_population_ref':picking.name,'dmc_sample_method':'full','dmc_sample_refs':picking.name,'dmc_cause':'وثيقة المورد غير مكتملة','dmc_effect':'تأخير الاستلام','dmc_recommendation':'فحص وثائق المورد قبل وصول البضاعة','dmc_severity':'high','dmc_owner_id':maker.id,'dmc_due_date':due})
        wp.action_dmc_finding();finding=wp.dmc_finding_id;self.assertIn(audit,finding.audit_ids)
        audit.write({'dmc_summary':'قصور موثق، تم منع الترحيل قبل القبول؛ يلزم متابعة الإجراء','dmc_actual_hours':2,'dmc_hours_evidence':'QA 2h'})
        audit.action_dmc_submit();self.deny(AccessError,audit.button_close)
        audit.with_user(audit_reviewer).button_close();self.assertEqual(audit.dmc_stage,'issued');self.assertEqual(audit.dmc_open_findings,1)
        finding.with_user(maker).write({'dmc_response_position':'agree','dmc_management_response':'قبول الملاحظة ومعالجة الوثائق قبل الاستلام'})
        finding.with_user(maker).action_dmc_submit_management_response()
        corrective=e['mgmtsystem.action'].with_user(maker).create({'name':'معالجة ملاحظة التدقيق','company_id':c.id,'user_id':maker.id,'date_deadline':due,'type_action':'correction'})
        finding.with_user(audit_reviewer).write({'analysis':'تقصير في قائمة الوثائق قبل الاستلام','action_comments':'التأكد من اكتمال قائمة وثائق المورد قبل الاستلام وإعادة الاختبار','action_ids':[fields.Command.set(corrective.ids)],'evaluation_comments':f'إعادة فحص {accepted.name} ومطابقة 10 وحدات','stage_id':e.ref('mgmtsystem_nonconformity.stage_open').id})
        corrective.with_user(maker).write({'stage_id':e.ref('mgmtsystem_action.stage_close').id})
        finding.with_user(audit_reviewer).write({'dmc_retest_ref':f'{accepted.name}; {picking.name}; {nc.ref}','dmc_retest_result':'effective'})
        finding.with_user(audit_reviewer).action_dmc_confirm_retest()
        finding.with_user(audit_reviewer).write({'stage_id':e.ref('mgmtsystem_nonconformity.stage_done').id})
        self.assertEqual(finding.state,'done');self.assertEqual(audit.dmc_open_findings,0)
        program.with_user(audit_reviewer).action_close()
        self.mark('04_AUDIT_FINDING_CLOSURE',audit=audit.reference,finding=finding.ref,issued=audit.dmc_stage,open_findings=audit.dmc_open_findings)
        # 5 posted native invoice, actual receivable, collection and financial reconciliation.
        ac=e['account.account'];a=lambda name,code,typ,rec=False:ac.create({'name':name,'code':code,'account_type':typ,'reconcile':rec,'company_ids':[fields.Command.set(c.ids)]})
        ar=a('QA trade receivable','997701','asset_receivable',True);income=a('QA trade income','997702','income');cash=a('QA settlement clearing','997703','asset_current')
        sj=e['account.journal'].create({'name':'QA invoices E2E','code':'QE2S','type':'sale','company_id':c.id,'default_account_id':income.id})
        j=e['account.journal'].create({'name':'QA settlement E2E','code':'QE2J','type':'general','company_id':c.id})
        customer=e['res.partner'].create({'name':'عميل اختبار الدورة','property_account_receivable_id':ar.id})
        inv=e['account.move'].create({'move_type':'out_invoice','journal_id':sj.id,'company_id':c.id,'partner_id':customer.id,'invoice_date':today,'date':today,'invoice_date_due':today,'invoice_line_ids':[fields.Command.create({'name':item.name,'account_id':income.id,'quantity':10,'price_unit':150,'tax_ids':[fields.Command.clear()]})]})
        inv.action_post();line=inv.line_ids.filtered(lambda l:l.account_id==ar);self.assertEqual(line.amount_residual,1500)
        case=e['dmc.collection.case'].with_user(fin).create({'move_line_id':line.id,'assigned_id':fin.id,'next_followup':today,'note':'ملف تحصيل تجريبي مرتبط بفاتورة أصلية'})
        self.deny(ValidationError,case.action_submit_close)
        monitor=e['dmc.risk.monitor'].with_user(fin).create({'kind':'credit','partner_id':customer.id});monitor.action_calculate();self.assertEqual(monitor.total_amount,1500)
        kpi=e['dmc.trade.kpi.review'].with_user(fin).create({'area_filter':'collections','date_from':today.replace(day=1),'date_to':today});kpi.action_calculate()
        metric=kpi.line_ids.filtered(lambda l:l.code=='COL01');source=e['account.move.line'].search(metric.action_open_source()['domain']);self.assertIn(line,source)
        self.assertAlmostEqual(metric.value,sum(source.mapped('amount_residual')))
        self.deny(AccessError,monitor.with_user(outsider).action_calculate)
        payment=e['account.move'].create({'journal_id':j.id,'date':today,'line_ids':[fields.Command.create({'name':'QA settlement','account_id':ar.id,'partner_id':customer.id,'credit':1500,'date_maturity':today}),fields.Command.create({'name':'QA clearing','account_id':cash.id,'debit':1500})]})
        payment.action_post();(line+payment.line_ids.filtered(lambda l:l.account_id==ar)).reconcile()
        case.action_submit_close();self.deny(AccessError,case.action_validate_close);case.with_user(fin_reviewer).action_validate_close()
        self.assertEqual(case.state,'closed');self.assertTrue(case.currency_id.is_zero(case.residual))
        close=e['dmc.audit.financial.close'].with_user(fin).create({'name':'QA إقفال الذمة بعد التسوية','category':'receivable','cutoff':today,'account_id':ar.id,'source_ref':f'{inv.name}/{payment.name}','source_file':evidence,'source_amount':0,'scope':'حساب الذمة الاصطناعي المحدد'})
        close.action_submit();self.deny(AccessError,close.action_approve);close.with_user(fin_reviewer).action_approve();self.assertEqual(close.match_state,'matched');self.assertEqual(close.variance,0)
        self.mark('05_NATIVE_INVOICE_COLLECTION_CLOSE',invoice=inv.name,initial=1500,residual=case.residual,ledger=close.ledger_amount,variance=close.variance)
        # 6 management review consuming actual issued audit, approved risk and KPI snapshot.
        review=e['mgmtsystem.review'].create({'name':'مراجعة الإدارة لاختبار الدورة الكاملة','date':fields.Datetime.now(),'company_id':c.id,'dmc_managed':True,'dmc_period_from':today.replace(day=1),'dmc_period_to':today,'dmc_reviewer_id':board.id,'user_ids':[fields.Command.set([board.id,e.uid])],'dmc_audit_ids':[fields.Command.set(audit.ids)],'dmc_risk_ids':[fields.Command.set(risk.ids)],'dmc_input_notes':f'استلام {picking.name}؛ تدقيق {audit.reference}؛ إقفال {close.name}','dmc_board_ref':'QA synthetic minutes','dmc_board_file':evidence,'conclusion':'نجح السيناريو؛ لا يمثل بيانات إنتاجية','dmc_unscheduled_reason':'اختبار قبول معزول'})
        review.write({name:f'دليل سيناريو QA: {picking.name} / {inv.name} / {finding.ref}' for name in review._structured_inputs})
        review.action_dmc_snapshot();self.assertEqual(len(review.dmc_snapshot_ids),88)
        self.assertEqual(review.dmc_snapshot_ids.filtered(lambda x:x.code=='GRC02').value,'1.00')
        follow=e['mgmtsystem.action'].create({'name':'متابعة قرار الإدارة التجريبي','company_id':c.id,'user_id':maker.id,'date_deadline':due,'type_action':'correction'})
        e['mgmtsystem.review.line'].create({'name':'قرار متابعة وثائق المورد','review_id':review.id,'company_id':c.id,'decision':'استمرار التحقق من الوثائق قبل الاستلام','dmc_decision_kind':'action','action_id':follow.id})
        review.action_dmc_submit();self.deny(AccessError,review.button_close);review.with_user(board).button_close()
        self.assertEqual(review.dmc_stage,'issued')
        follow.write({'dmc_review_evidence_ref':picking.name,'dmc_review_evidence_file':evidence,'dmc_review_effectiveness_note':'تمت مطابقة الاستلام مع الفحص المقبول'})
        follow.with_user(board).action_dmc_verify_review();self.assertTrue(follow.stage_id.is_ending)
        html,fmt=e['ir.actions.report']._render_qweb_html('dmc_trade_quality.report_performance_review',[review.id])
        self.assertEqual(fmt,'html');self.assertIn('قرار متابعة وثائق المورد',html.decode())
        self.mark('06_BOARD_KPI_ACTION_REPORT',review=review.id,snapshot=len(review.dmc_snapshot_ids),decision_closed=follow.stage_id.is_ending)
        self.mark('COMPLETE',source_receipt=picking.name,source_invoice=inv.name,review=review.id)

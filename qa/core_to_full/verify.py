from odoo.exceptions import UserError,AccessError
from odoo.tests import new_test_user
names='document_page_approval document_page_environment_manual document_page_environmental_aspect document_page_health_safety_manual document_page_procedure document_page_quality_manual document_page_work_instruction mgmtsystem_action mgmtsystem_audit mgmtsystem_environment mgmtsystem_hazard mgmtsystem_health_safety mgmtsystem_info_security_manual mgmtsystem_information_security mgmtsystem_kpi mgmtsystem_nonconformity mgmtsystem_quality mgmtsystem_review mgmtsystem_security_event'.split()
modules=env['ir.module.module']; states={m.name:m.state for m in modules.search([('name','in',names)])};assert all(states.get(n)=='installed' for n in names),states
values=env['res.config.settings'].default_get(['module_'+n for n in names]);assert all(values.get('module_'+n) for n in names),values
assert modules.search([('name','=','dmc_trade_quality')]).latest_version=='19.0.1.11.9'
assert 'Yahya alnajjar' in modules.search([('name','=','mgmtsystem')]).author
p=env['ir.config_parameter'].sudo();page=env['document.page'].browse(int(p.get_param('qa.core_retained_page_id'))).exists(); assert page and 'سجل اختبار الاحتفاظ' in page.content
ids=list(map(int,p.get_param('qa.core_retained_history_ids').split(',')));history=env['document.page.history'].browse(ids).exists();assert len(history)==len(ids) and all(h.state=='approved' and h.page_id==page for h in history)
print('RETAINED ARABIC DOCUMENT AND APPROVED HISTORY VERIFIED', page.id, ids)
author=new_test_user(env,login='qa_author',groups='document_page.group_document_editor',name='كاتب الاختبار',lang='ar_001');reviewer=new_test_user(env,login='qa_reviewer',groups='document_page_approval.group_document_approver_user',name='مراجع الاختبار',lang='ar_001')
group=env.ref('document_page_approval.group_document_approver_user');category=env['document.page'].create({'name':'تصنيف اختبار اعتماد مستقل','type':'category','approval_required':True,'approver_gid':group.id})
new=env['document.page'].with_user(author).create({'name':'وثيقة اعتماد مستقلة','type':'content','parent_id':category.id,'content':'<p>إجراء تجريبي للمراجعة</p>'});hist=env['document.page.history'].search([('page_id','=',new.id),('state','=','to approve')],limit=1);assert hist and hist.create_uid==author and not new.history_head
try:
 with env.cr.savepoint():hist.with_user(author).action_approve()
except (UserError,AccessError):pass
else:raise AssertionError('Author without approval role unexpectedly approved')
hist.with_user(reviewer).action_approve();assert hist.state=='approved' and hist.approved_uid==reviewer and 'إجراء تجريبي' in new.content
print('ROLE SEPARATION VERIFIED: non-approver rejected, reviewer approved')
print('SETTINGS VERIFIED AFTER UI SAVE:',len(names));env.cr.rollback()

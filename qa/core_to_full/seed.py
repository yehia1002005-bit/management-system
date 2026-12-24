admin=env.ref('base.user_admin'); admin.write({'lang':'ar_001','tz':'Asia/Aden','password':'core_qa_ephemeral_password'})
page=env['document.page'].create({'name':'وثيقة ضبط قائمة قبل الترقية','type':'content','content':'<p>سجل اختبار الاحتفاظ بالمستند العربي</p>'})
assert 'سجل اختبار الاحتفاظ' in page.content
history=env['document.page.history'].search([('page_id','=',page.id)])
assert history, 'No original history'
env['ir.config_parameter'].sudo().set_param('qa.core_retained_page_id',str(page.id))
env['ir.config_parameter'].sudo().set_param('qa.core_retained_history_ids',','.join(map(str,history.ids)))
for n in ['document_page_approval','mgmtsystem_environment','mgmtsystem_health_safety','mgmtsystem_information_security','mgmtsystem_kpi']:
 assert not env['ir.module.module'].search([('name','=',n)]), n
print('CORE MARKER CREATED',page.id,len(history));env.cr.commit()

from pathlib import Path
from playwright.sync_api import sync_playwright
import re,time
base='http://127.0.0.1:8069'; evidence=Path('qa-logs');evidence.mkdir(exist_ok=True)
names='document_page_approval document_page_environment_manual document_page_environmental_aspect document_page_health_safety_manual document_page_procedure document_page_quality_manual document_page_work_instruction mgmtsystem_action mgmtsystem_audit mgmtsystem_environment mgmtsystem_hazard mgmtsystem_health_safety mgmtsystem_info_security_manual mgmtsystem_information_security mgmtsystem_kpi mgmtsystem_nonconformity mgmtsystem_quality mgmtsystem_review mgmtsystem_security_event'.split()
with sync_playwright() as p:
 browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(60000);page.on('pageerror',lambda error:print('BROWSER ERROR',error,flush=True))
 def checkbox(name):return page.locator(f'[name="module_{name}"] input[type=checkbox]').first
 def open_settings():
  page.goto(base+'/odoo/mgmtsystem-settings',wait_until='domcontentloaded',timeout=180000)
  page.get_by_text('Yahya alnajjar',exact=True).wait_for(timeout=180000)
  assert page.locator('html').get_attribute('lang').startswith('ar'), 'Expected Arabic language'
  assert page.locator('body.o_rtl').count()==1 and page.locator('.o_base_settings_view').evaluate("el => getComputedStyle(el).direction")=='rtl', 'Expected native Odoo RTL settings layout'
  assert page.get_by_text('y.alnajjar@outlook.sa',exact=True).is_visible()
  assert page.get_by_text('19.0.1.11.9',exact=True).is_visible()
 def save(stage):
  save=page.get_by_role('button',name=re.compile(r'^(Save|حفظ)$')).first
  save.wait_for(timeout=60000)
  with page.expect_response(lambda response: 'res.config.settings' in response.url and '/execute' in response.url,timeout=180000) as delivery:
   save.click()
  result=delivery.value.json();assert not result.get('error'),result.get('error');print('SETTINGS SAVE RPC COMPLETED',stage,flush=True)
  # Re-open the actual settings form after modules initialize and client reload.
  open_settings();page.screenshot(path=str(evidence/f'{stage}.png'),full_page=True)
 try:
  page.goto(base+'/web/login?db=grc_core_qa',wait_until='domcontentloaded',timeout=120000)
  page.locator('input[name=login]').fill('admin');page.locator('input[name=password]').fill('core_qa_ephemeral_password');page.locator('button[type=submit]').click();page.wait_for_url('**/odoo**',timeout=120000)
  open_settings();page.screenshot(path=str(evidence/'before.png'),full_page=True)
  assert not checkbox('document_page_approval').is_checked()
  checkbox('document_page_approval').check();save('approval');assert checkbox('document_page_approval').is_checked()
  missing=[n for n in names if not checkbox(n).is_checked()]
  print('MISSING OPTIONS AFTER APPROVAL:',missing,flush=True)
  for n in missing:checkbox(n).check()
  if missing:save('full-settings')
  assert all(checkbox(n).is_checked() for n in names)
  print('ARABIC BROWSER SETTINGS SAVED AND REOPENED:',len(names),flush=True)
 except Exception:
  page.screenshot(path=str(evidence/'failure.png'),full_page=True);(evidence/'failure.html').write_text(page.content());raise
 finally:browser.close()

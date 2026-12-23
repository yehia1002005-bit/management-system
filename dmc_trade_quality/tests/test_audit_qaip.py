import base64
from datetime import timedelta
from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.exceptions import AccessError,ValidationError
from odoo.tests import TransactionCase,tagged
from odoo.tests.common import new_test_user

@tagged('post_install','-at_install')
class TestAuditQAIP(TransactionCase):
    def test_independent_quality_assessment(self):
        c=self.env.company
        unit='base.group_user,mgmtsystem.group_mgmtsystem_user_manager'
        maker=new_test_user(self.env,login='dmc_qaip_maker',groups=unit,company_id=c.id)
        reviewer=new_test_user(self.env,login='dmc_qaip_checker',groups=unit,company_id=c.id)
        assessor=new_test_user(self.env,login='dmc_qaip_assessor',groups='base.group_user,mgmtsystem.group_mgmtsystem_auditor',company_id=c.id)
        today=fields.Date.today(); evidence=base64.b64encode(b'QA synthetic')
        r=self.env['dmc.audit.quality.assessment'].with_user(maker).create({'name':'QA internal','kind':'internal','company_id':c.id,'period_from':today-timedelta(days=10),'period_to':today,'assessor_id':assessor.id,'qualification':'QA assessor','scope':'QA scope','methodology':'QA review','conclusion':'conforms','result_summary':'QA test only','evidence_ref':'QA ref','evidence':evidence,'board_ref':'QA board','board_evidence':evidence})
        r.action_submit()
        with self.assertRaises(AccessError):r.action_approve()
        r.with_user(reviewer).action_approve()
        self.assertEqual(r.next_due,today+relativedelta(years=1))
        with self.assertRaises(AccessError):r.write({'result_summary':'altered'})
        r.with_user(reviewer).action_close()
        self.assertEqual(r.state,'closed')

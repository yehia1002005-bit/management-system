# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
import base64
from datetime import datetime, time, timedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestHRDepartmentKPIs(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'QA HR performance company'})
        cls.other = cls.env['res.company'].create({'name': 'QA other HR company'})
        cls.today = fields.Date.context_today(cls.env['hr.employee'].with_context(tz='UTC'))
        cls.yesterday = cls.today-timedelta(days=1)
        cls.start = cls.today-timedelta(days=60)
        cls.env.user.tz = 'UTC'
        cls.hr_groups = 'base.group_user,hr.group_hr_manager,mgmtsystem.group_mgmtsystem_manager'
        cls.hr_only = new_test_user(cls.env, login='qa_hr_kpi_manager', groups=cls.hr_groups,
                                  company_id=cls.company.id, company_ids=[fields.Command.set(cls.company.ids)])
        cls.hr_full = new_test_user(cls.env, login='qa_hr_kpi_full', groups=cls.hr_groups+
                                  ',hr_attendance.group_hr_attendance_manager,hr_holidays.group_hr_holidays_manager',
                                  company_id=cls.company.id, company_ids=[fields.Command.set(cls.company.ids)])
        cls.hr_reviewer = new_test_user(cls.env, login='qa_hr_kpi_reviewer',
                                      groups=cls.hr_groups+',mgmtsystem.group_mgmtsystem_user_manager',
                                      company_id=cls.company.id, company_ids=[fields.Command.set(cls.company.ids)])
        cls.viewer = new_test_user(cls.env, login='qa_hr_kpi_unrelated', groups='base.group_user,mgmtsystem.group_mgmtsystem_manager',
                                 company_id=cls.company.id, company_ids=[fields.Command.set(cls.company.ids)])

    def _review(self, user, start=False, end=False):
        model = self.env['dmc.trade.kpi.review'].with_user(user).with_company(self.company).with_context(tz='UTC')
        wizard = model.create({'area_filter': 'hr', 'date_from': start or self.yesterday,
                               'date_to': end or self.today, 'timezone': 'UTC'})
        wizard.action_calculate()
        return {r.code:r for r in wizard.line_ids}

    def _employee(self, name, company=None, **vals):
        company = company or self.company
        return self.env['hr.employee'].with_company(company).create({'name':name,'company_id':company.id,**vals})

    def test_01_hr_contract_structure_company_scope_and_drilldown(self):
        dep = self.env['hr.department'].with_company(self.company).create({'name':'QA HR department','company_id':self.company.id})
        job = self.env['hr.job'].with_company(self.company).create({'name':'QA HR job','company_id':self.company.id})
        self._employee('QA current', contract_date_start=self.start, department_id=dep.id, job_id=job.id)
        expiring = self._employee('QA renewing', contract_date_start=self.start,
                                  contract_date_end=self.today+timedelta(days=15),work_permit_expiration_date=self.today+timedelta(days=20))
        expired = self._employee('QA ended contract', contract_date_start=self.start,
                                 contract_date_end=self.yesterday)
        missing = self._employee('QA undated',work_permit_expiration_date=self.yesterday)
        # External contractors are not counted as salaried employee/worker contracts.
        self._employee('QA contractor',employee_type='contractor')
        self._employee('QA other company',company=self.other,
                       contract_date_start=self.start,contract_date_end=self.yesterday)
        rows = self._review(self.hr_full)
        for code,value,pop in [('HR07',50,4),('HR08',1,4),('HR09',1,4),
                               ('HR10',4,5),('HR11',4,5),('HR12',2,2)]:
            self.assertEqual(rows[code].status,'measured',code)
            self.assertEqual(rows[code].sample_count,pop,code)
            self.assertAlmostEqual(rows[code].value,value,places=4,msg=code)
        action = rows['HR08'].action_open_source()
        model = self.env[action['res_model']].with_user(self.hr_full).with_company(self.company).with_context(**action['context'])
        self.assertEqual(model.search(action['domain']).ids,expired.ids)
        population = rows['HR08'].action_open_population()
        self.assertEqual(len(model.search(population['domain'])),4)
        self.assertNotIn(expiring,model.search(action['domain']))
        self.assertNotIn(missing,model.search(action['domain']))
        import json
        charts=json.loads(rows['HR07'].review_id.dashboard_chart_data)['operations']
        self.assertEqual(len(charts),5)
        self.assertEqual(charts[2]['total'],4)
        self.assertEqual([segment['count'] for segment in charts[2]['segments']],[2,1,1])

    def test_02_attendance_record_population_zero_and_security(self):
        emp = self._employee('QA attendance', contract_date_start=self.start)
        attendance = self.env['hr.attendance'].with_company(self.company)
        attendance.create([{'employee_id':emp.id,'check_in':datetime.combine(self.yesterday,time(8)),
                            'check_out':datetime.combine(self.yesterday,time(10)),
                            'in_mode':'manual','out_mode':'manual'},
                           {'employee_id':emp.id,'check_in':datetime.combine(self.yesterday,time(11)),
                            'check_out':datetime.combine(self.yesterday,time(13)),
                            'in_mode':'kiosk','out_mode':'kiosk'}])
        other_emp = self._employee('QA other attendance',company=self.other,contract_date_start=self.start)
        attendance.with_company(self.other).create({'employee_id':other_emp.id,
                                                   'check_in':datetime.combine(self.yesterday,time(8)),
                                                   'check_out':datetime.combine(self.yesterday,time(10))})
        full = self._review(self.hr_full)
        self.assertEqual(full['HR14'].sample_count,2)
        self.assertAlmostEqual(full['HR14'].value,50)
        source=full['HR14'].action_open_source()
        self.assertEqual(len(attendance.with_user(self.hr_full).search(source['domain'])),2)
        self.assertEqual(full['HR13'].value_display,'—')  # no leave source population
        # A manager without attendance/time-off source roles cannot see values
        # even though they may manage the HR employee directory.
        no_source = self._review(self.hr_only)
        self.assertFalse(self.hr_only.has_group('hr_attendance.group_hr_attendance_manager'))
        self.assertEqual(no_source['HR14'].status,'restricted')
        self.assertEqual(no_source['HR14'].value_display,'—')
        self.assertFalse(no_source['HR14'].target_set)
        with self.assertRaises(AccessError):
            no_source['HR14'].action_open_source()

    def test_03_no_population_and_optional_sources_are_honest(self):
        rows=self._review(self.hr_full)
        for code in ('HR07','HR08','HR12','HR13','HR14','HR17'):
            self.assertEqual(rows[code].status,'no_data',code)
            self.assertEqual(rows[code].value_display,'—',code)
            self.assertEqual(rows[code].sample_count,0,code)
        if 'hr.applicant' not in self.env:
            self.assertEqual(rows['HR18'].status,'blocked')
            self.assertEqual(rows['HR19'].status,'blocked')
            self.assertEqual(rows['HR20'].status,'blocked')
        if 'hr.resume.line' not in self.env:
            self.assertEqual(rows['HR21'].status,'blocked')

    def _evidence(self, code, maker=None, **vals):
        definition=self.env['dmc.trade.kpi.definition'].search([('code','=',code)])
        return self.env['dmc.trade.kpi.evidence'].with_user(maker or self.hr_only).with_company(self.company).create({
            'company_id':self.company.id,'definition_id':definition.id,
            'date_from':self.yesterday,'date_to':self.yesterday,
            'numerator':8,'denominator':10,'sample_count':10,
            'source_reference':'QA approved aggregated source','policy_note':'QA documented scope',
            'evidence_file':base64.b64encode(b'QA summary; no employee data'),
            'evidence_filename':'QA.txt',**vals})

    def test_04_hr_evidence_independent_review_and_confidentiality(self):
        ev = self._evidence('HR23')
        ev.action_submit()
        with self.assertRaises(AccessError):
            ev.action_approve()
        ev.with_user(self.hr_reviewer).action_approve()
        self.assertEqual(ev.state,'approved')
        self.assertEqual(ev.result,80)
        rows=self._review(self.hr_only,self.yesterday,self.yesterday)
        self.assertEqual(rows['HR23'].status,'verified')
        self.assertEqual(rows['HR23'].value,80)
        self.assertEqual(self.env[ev._name].with_user(self.viewer).search_count([('id','=',ev.id)]),0)
        with self.assertRaises(AccessError):
            self._evidence('HR27')
        too_small=self._evidence('HR29',numerator=4,denominator=5,sample_count=5)
        with self.assertRaises(ValidationError):
            too_small.action_submit()

    def test_05_target_source_roles_for_direct_read(self):
        target=self.env['dmc.trade.kpi.target'].with_user(self.hr_full).with_company(self.company).create({
            'company_id':self.company.id,'definition_id':self.env.ref('dmc_trade_quality.kpi_hr14').id,
            'date_from':self.yesterday,'date_to':self.today,'value':20,
            'reason':'QA policy','approval_ref':'QA decision'})
        self.assertEqual(self.env[target._name].with_user(self.hr_full).search_count([('id','=',target.id)]),1)
        self.assertEqual(self.env[target._name].with_user(self.hr_only).search_count([('id','=',target.id)]),0)
        self.assertEqual(self.env[target._name].with_user(self.viewer).search_count([('id','=',target.id)]),0)
        with self.assertRaises(AccessError):
            target.with_user(self.hr_only).read(['value'])

    def test_06_optional_recruitment_and_learning_real_sources(self):
        if 'hr.applicant' not in self.env or 'hr.resume.line' not in self.env:
            self.skipTest('Optional Recruitment and Skills applications not installed')
        user = new_test_user(self.env,login='qa_hr_kpi_recruitment',
                             groups=self.hr_groups+',hr_recruitment.group_hr_recruitment_manager',
                             company_id=self.company.id,company_ids=[fields.Command.set(self.company.ids)])
        job=self.env['hr.job'].with_company(self.company).create({
            'name':'QA vacancies','company_id':self.company.id,'no_of_recruitment':3})
        stage=self.env['hr.recruitment.stage'].create({'name':'QA hired','hired_stage':True,'sequence':999})
        applicant=self.env['hr.applicant'].with_company(self.company).create({
            'partner_name':'QA applicant','company_id':self.company.id,'job_id':job.id})
        applicant.stage_id=stage
        self.assertTrue(applicant.date_closed)
        emp=self._employee('QA learner',contract_date_start=self.start)
        second=self._employee('QA learner two',contract_date_start=self.start)
        outsider=self._employee('QA outsider learner',company=self.other,contract_date_start=self.start)
        course=self.env['hr.resume.line.type'].create({'name':'QA course','is_course':True})
        self.env['hr.resume.line'].create([
            {'employee_id':person.id,'name':'QA course record','line_type_id':course.id,
             'date_start':self.yesterday,'date_end':self.today}
            for person in (emp,emp,second,outsider)
        ])
        rows=self._review(user)
        self.assertEqual(rows['HR18'].status,'measured')
        self.assertEqual(rows['HR18'].sample_count,1)
        self.assertEqual(rows['HR18'].value,job.no_of_recruitment)
        self.assertEqual(rows['HR19'].value,1)
        self.assertEqual(rows['HR20'].status,'measured')
        self.assertEqual(rows['HR20'].sample_count,1)
        self.assertGreaterEqual(rows['HR20'].value,0)
        self.assertEqual(rows['HR21'].value,2)
        self.assertEqual(rows['HR21'].sample_count,3)
        self.assertEqual(self._review(self.hr_only)['HR19'].status,'restricted')

# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
from odoo import fields, models

SECTORS = [
    ('trading','الاستيراد والتجارة والتوزيع'),
    ('construction','المقاولات وإدارة المشاريع'),
    ('assets','إدارة الأصول والثروات'),
    ('manufacturing','التصنيع والإنتاج'),
    ('common','مشترك بين الأنشطة'),
]

class Company(models.Model):
    _inherit = 'res.company'
    dmc_sector_trading = fields.Boolean(string='استيراد وبيع الحديد والأخشاب')
    dmc_sector_construction = fields.Boolean(string='المقاولات وإدارة المشاريع')
    dmc_sector_assets = fields.Boolean(string='إدارة الأصول والثروات')
    dmc_sector_manufacturing = fields.Boolean(string='التصنيع والإنتاج')

    def dmc_active_sectors(self):
        self.ensure_one()
        return ['common'] + [sector for sector in ['trading','construction','assets','manufacturing'] if self['dmc_sector_'+sector]]

class ConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'
    dmc_sector_trading = fields.Boolean(related='company_id.dmc_sector_trading',readonly=False)
    dmc_sector_construction = fields.Boolean(related='company_id.dmc_sector_construction',readonly=False)
    dmc_sector_assets = fields.Boolean(related='company_id.dmc_sector_assets',readonly=False)
    dmc_sector_manufacturing = fields.Boolean(related='company_id.dmc_sector_manufacturing',readonly=False)

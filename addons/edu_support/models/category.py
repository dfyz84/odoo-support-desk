from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SupportCategory(models.Model):
    _name = 'edu.support.category'
    _description = 'Support Category'
    _order = 'name'

    name = fields.Char(string='Название', required=True)
    code = fields.Char(string='Код', required=True)
    description = fields.Text(string='Описание')
    active = fields.Boolean(string='Активна', default=True)
    ticket_ids = fields.One2many('edu.support.ticket', 'category_id', string='Обращения')

    @api.constrains('code')
    def _check_code(self):
        for category in self:
            same = self.env['edu.support.category'].search_count([
                ('code', '=', category.code), ('id', '!=', category.id)])
            if same:
                raise ValidationError('Код категории уже используется.')

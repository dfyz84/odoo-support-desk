from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class SupportTicket(models.Model):
    _name = 'edu.support.ticket'
    _description = 'Support Ticket'
    _order = 'create_date desc'
    _rec_name = 'number'

    SLA_HOURS = {'low': 48, 'normal': 24, 'high': 8, 'critical': 4}

    number = fields.Char(string='Номер', readonly=True, copy=False,
                         default=lambda self: self.env['ir.sequence'].next_by_code('edu.support.ticket') or '/')
    subject = fields.Char(string='Тема', required=True)
    description = fields.Text(string='Описание', required=True)
    category_id = fields.Many2one('edu.support.category', string='Категория',
                                  required=True, ondelete='restrict')
    reporter_id = fields.Many2one('res.users', string='Заявитель', required=True,
                                  default=lambda self: self.env.user, readonly=True)
    engineer_id = fields.Many2one('res.users', string='Специалист')
    priority = fields.Selection([
        ('low', 'Низкий'),
        ('normal', 'Обычный'),
        ('high', 'Высокий'),
        ('critical', 'Критический'),
    ], string='Приоритет', default='normal', required=True)
    state = fields.Selection([
        ('new', 'Новый'),
        ('in_progress', 'В работе'),
        ('pending', 'Ожидает ответа'),
        ('resolved', 'Решён'),
        ('closed', 'Закрыт'),
    ], string='Статус', default='new', required=True, readonly=True)
    sla_deadline = fields.Datetime(string='Срок решения',
                                   compute='_compute_sla_deadline', store=True)
    resolved_at = fields.Datetime(string='Дата решения', readonly=True, copy=False)
    sla_status = fields.Selection([
        ('on_time', 'В работе'),
        ('overdue', 'Просрочен'),
        ('met', 'Решён в срок'),
        ('failed', 'Решён с опозданием'),
    ], string='SLA', compute='_compute_sla_status')
    resolution_note = fields.Text(string='Описание решения')
    can_manage = fields.Boolean(string='Может назначать', compute='_compute_can_manage')

    @api.depends('create_date', 'priority')
    def _compute_sla_deadline(self):
        for ticket in self:
            start = ticket.create_date or fields.Datetime.now()
            hours = self.SLA_HOURS.get(ticket.priority, 24)
            ticket.sla_deadline = start + timedelta(hours=hours)

    @api.depends('sla_deadline', 'resolved_at')
    def _compute_sla_status(self):
        now = fields.Datetime.now()
        for ticket in self:
            if not ticket.sla_deadline:
                ticket.sla_status = False
            elif ticket.resolved_at:
                ticket.sla_status = ('met' if ticket.resolved_at <= ticket.sla_deadline else 'failed')
            else:
                ticket.sla_status = ('overdue' if now > ticket.sla_deadline else 'on_time')

    @api.depends_context('uid')
    def _compute_can_manage(self):
        can = self.env.user.has_group('edu_support.group_support_manager')
        for ticket in self:
            ticket.can_manage = can

    def _is_manager(self):
        return self.env.user.has_group('edu_support.group_support_manager')

    def _is_engineer(self):
        return self.env.user.has_group('edu_support.group_support_engineer')

    @api.model_create_multi
    def create(self, vals_list):
        manager = self._is_manager()
        for vals in vals_list:
            if not manager:
                vals['reporter_id'] = self.env.uid
            vals['state'] = 'new'
            vals['engineer_id'] = False
            vals['resolved_at'] = False
        return super().create(vals_list)

    def write(self, vals):
        manager = self._is_manager()
        if 'reporter_id' in vals:
            raise AccessError('Заявителя изменить нельзя.')
        if ('engineer_id' in vals or 'priority' in vals) and not manager:
            raise AccessError('Назначать специалиста и менять приоритет может только руководитель.')
        if 'resolved_at' in vals:
            raise AccessError('Время решения устанавливается автоматически.')
        allowed = {
            'new': ('in_progress',),
            'in_progress': ('pending', 'resolved'),
            'pending': ('in_progress', 'resolved'),
            'resolved': ('in_progress', 'closed'),
            'closed': (),
        }
        for ticket in self:
            new_state = vals.get('state', ticket.state)
            if new_state != ticket.state:
                if new_state not in allowed[ticket.state]:
                    raise ValidationError('Недопустимый переход статуса.')
                if not manager:
                    if self._is_engineer():
                        if ticket.engineer_id != self.env.user:
                            raise AccessError('Это обращение назначено другому специалисту.')
                        if ticket.state == 'resolved' and new_state == 'in_progress':
                            raise AccessError('Вернуть обращение в работу может заявитель или руководитель.')
                    else:
                        if ticket.reporter_id != self.env.user:
                            raise AccessError('Это обращение другого заявителя.')
                        if ticket.state != 'resolved' or new_state not in ('in_progress', 'closed'):
                            raise AccessError('Заявитель может закрыть решённое обращение или вернуть его в работу.')
            elif not manager:
                if self._is_engineer():
                    if ticket.engineer_id != self.env.user:
                        raise AccessError('Это обращение назначено другому специалисту.')
                else:
                    if ticket.reporter_id != self.env.user:
                        raise AccessError('Это обращение другого заявителя.')
                    if ticket.state != 'new':
                        raise AccessError('Изменять обращение можно только до начала работы.')
                    if set(vals) - {'subject', 'description', 'category_id'}:
                        raise AccessError('Можно изменить только тему, описание и категорию.')
            values = dict(vals)
            if new_state != ticket.state:
                if new_state == 'resolved':
                    values['resolved_at'] = fields.Datetime.now()
                elif new_state == 'in_progress' and ticket.state == 'resolved':
                    values['resolved_at'] = False
            super(SupportTicket, ticket).write(values)
        return True

    def _check_engineer_action(self, ticket):
        if ticket._is_manager():
            return
        if not ticket._is_engineer() or ticket.engineer_id != self.env.user:
            raise AccessError('Действие доступно назначенному специалисту или руководителю.')

    def action_take(self):
        for ticket in self:
            if not ticket._is_engineer() and not ticket._is_manager():
                raise AccessError('Взять обращение может только специалист или руководитель.')
            if ticket.state != 'new':
                raise ValidationError('Взять в работу можно только новое обращение.')
            if ticket.engineer_id and ticket.engineer_id != self.env.user:
                raise AccessError('Обращение уже назначено другому специалисту.')
            super(SupportTicket, ticket).write({
                'engineer_id': self.env.user.id,
                'state': 'in_progress',
            })
        return True

    def action_wait(self):
        for ticket in self:
            self._check_engineer_action(ticket)
            if ticket.state != 'in_progress':
                raise ValidationError('Запросить уточнение можно только по обращению в работе.')
            ticket.write({'state': 'pending'})
        return True

    def action_resume(self):
        for ticket in self:
            self._check_engineer_action(ticket)
            if ticket.state != 'pending':
                raise ValidationError('Возобновить можно только обращение, ожидающее ответа.')
            ticket.write({'state': 'in_progress'})
        return True

    def action_resolve(self):
        for ticket in self:
            self._check_engineer_action(ticket)
            if ticket.state not in ('in_progress', 'pending'):
                raise ValidationError('Решить можно только обращение в работе или ожидающее ответа.')
            ticket.write({'state': 'resolved'})
        return True

    def action_close(self):
        for ticket in self:
            if not ticket._is_manager() and ticket.reporter_id != self.env.user:
                raise AccessError('Закрыть обращение может заявитель или руководитель.')
            if ticket.state != 'resolved':
                raise ValidationError('Закрыть можно только решённое обращение.')
            ticket.write({'state': 'closed'})
        return True

    def action_reopen(self):
        for ticket in self:
            if not ticket._is_manager() and ticket.reporter_id != self.env.user:
                raise AccessError('Вернуть обращение в работу может заявитель или руководитель.')
            if ticket.state != 'resolved':
                raise ValidationError('Вернуть в работу можно только решённое обращение.')
            ticket.write({'state': 'in_progress'})
        return True

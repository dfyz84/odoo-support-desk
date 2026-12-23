from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessError, ValidationError


@tagged('post_install', '-at_install')
class TestSupport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.category = cls.env.ref('edu_support.category_software')
        cls.group_user = cls.env.ref('base.group_user')
        cls.g_user = cls.env.ref('edu_support.group_support_user')
        cls.g_eng = cls.env.ref('edu_support.group_support_engineer')
        cls.g_mgr = cls.env.ref('edu_support.group_support_manager')

        def make_user(login, name, group):
            return cls.env['res.users'].create({
                'name': name, 'login': login,
                'group_ids': [(6, 0, [cls.group_user.id, group.id])],
            })

        cls.requester = make_user('support_requester', 'Test Requester', cls.g_user)
        cls.requester2 = make_user('support_requester2', 'Test Requester 2', cls.g_user)
        cls.engineer = make_user('support_engineer', 'Test Engineer', cls.g_eng)
        cls.engineer2 = make_user('support_engineer2', 'Test Engineer 2', cls.g_eng)
        cls.manager = make_user('support_manager', 'Test Manager', cls.g_mgr)

    def _new_ticket(self, user=None, **kw):
        vals = {
            'subject': 'Test ticket',
            'description': 'Test description',
            'category_id': self.category.id,
        }
        vals.update(kw)
        return self.env['edu.support.ticket'].with_user(user or self.requester).create(vals)

    def test_create_defaults(self):
        ticket = self._new_ticket()
        self.assertEqual(ticket.state, 'new')
        self.assertEqual(ticket.reporter_id, self.requester)
        self.assertTrue(ticket.number.startswith('HD-'))

    def test_sla_deadlines(self):
        from datetime import timedelta
        t1 = self._new_ticket(priority='critical')
        self.assertEqual(t1.sla_deadline, t1.create_date + timedelta(hours=4))
        t2 = self._new_ticket(priority='normal')
        self.assertEqual(t2.sla_deadline, t2.create_date + timedelta(hours=24))

    def test_requester_cannot_assign(self):
        ticket = self._new_ticket()
        with self.assertRaises(AccessError):
            ticket.write({'engineer_id': self.engineer.id})

    def test_requester_cannot_change_state(self):
        ticket = self._new_ticket()
        with self.assertRaises(AccessError):
            ticket.write({'state': 'in_progress'})

    def test_manager_assigns_engineer(self):
        ticket = self._new_ticket()
        ticket.with_user(self.manager).write({'engineer_id': self.engineer.id,
                                              'priority': 'high'})
        self.assertEqual(ticket.engineer_id, self.engineer)
        self.assertEqual(ticket.priority, 'high')

    def test_engineer_takes_ticket(self):
        ticket = self._new_ticket()
        ticket.with_user(self.engineer).action_take()
        self.assertEqual(ticket.state, 'in_progress')
        self.assertEqual(ticket.engineer_id, self.engineer)

    def test_engineer_cannot_take_foreign(self):
        ticket = self._new_ticket()
        ticket.with_user(self.manager).write({'engineer_id': self.engineer.id})
        with self.assertRaises(AccessError):
            ticket.with_user(self.engineer2).action_take()

    def test_engineer_pending_flow(self):
        ticket = self._new_ticket()
        eng = ticket.with_user(self.engineer)
        eng.action_take()
        eng.action_wait()
        self.assertEqual(ticket.state, 'pending')
        eng.action_resume()
        self.assertEqual(ticket.state, 'in_progress')
        eng.action_resolve()
        self.assertEqual(ticket.state, 'resolved')
        self.assertTrue(ticket.resolved_at)

    def test_requester_cannot_resolve(self):
        ticket = self._new_ticket()
        ticket.with_user(self.engineer).action_take()
        with self.assertRaises(AccessError):
            ticket.with_user(self.requester).action_resolve()

    def test_reporter_closes_resolved(self):
        ticket = self._new_ticket()
        ticket.with_user(self.engineer).action_take()
        ticket.with_user(self.engineer).action_resolve()
        ticket.with_user(self.requester).action_close()
        self.assertEqual(ticket.state, 'closed')

    def test_reporter_reopens_resolved(self):
        ticket = self._new_ticket()
        ticket.with_user(self.engineer).action_take()
        ticket.with_user(self.engineer).action_resolve()
        self.assertTrue(ticket.resolved_at)
        ticket.with_user(self.requester).action_reopen()
        self.assertEqual(ticket.state, 'in_progress')
        self.assertFalse(ticket.resolved_at)

    def test_closed_is_final(self):
        ticket = self._new_ticket()
        ticket.with_user(self.engineer).action_take()
        ticket.with_user(self.engineer).action_resolve()
        ticket.with_user(self.requester).action_close()
        with self.assertRaises(ValidationError):
            ticket.with_user(self.manager).action_reopen()

    def test_record_rule_reporter(self):
        own = self._new_ticket()
        other = self._new_ticket(user=self.requester2)
        visible = self.env['edu.support.ticket'].with_user(self.requester).search([])
        self.assertIn(own, visible)
        self.assertNotIn(other, visible)

    def test_record_rule_engineer(self):
        free = self._new_ticket()
        mine = self._new_ticket()
        mine.with_user(self.engineer).action_take()
        visible = self.env['edu.support.ticket'].with_user(self.engineer2).search([])
        self.assertIn(free, visible)
        self.assertNotIn(mine, visible)


    def test_record_rule_manager(self):
        t1 = self._new_ticket()
        t2 = self._new_ticket(user=self.requester2)
        visible = self.env['edu.support.ticket'].with_user(self.manager).search([])
        self.assertIn(t1, visible)
        self.assertIn(t2, visible)

    def test_sla_overdue_and_failed(self):
        ticket = self._new_ticket(priority='critical')
        self.env.flush_all()
        self.env.cr.execute(
            "update edu_support_ticket set create_date = now() - interval '1 day', "
            "sla_deadline = now() - interval '20 hours' where id = %s", [ticket.id])
        ticket.invalidate_recordset(['sla_deadline', 'sla_status'])
        self.assertEqual(ticket.sla_status, 'overdue')
        ticket.with_user(self.engineer).action_take()
        ticket.with_user(self.engineer).action_resolve()
        ticket.invalidate_recordset(['sla_status'])
        self.assertEqual(ticket.sla_status, 'failed')

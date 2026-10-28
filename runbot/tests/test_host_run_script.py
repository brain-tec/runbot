from unittest.mock import call

from odoo.tools import mute_logger

from .common import RunbotCase


class TestHostRunScript(RunbotCase):

    def setUp(self):
        super().setUp()
        self.host = self.env['runbot.host'].create({'name': 'test_host'})
        self.build = self.Build.create({
            'params_id': self.base_params.id,
            'port': '1234',
            'host': self.host.name,
            'local_state': 'running',
        })
        self.db_ok = self.env['runbot.database'].create({'build_id': self.build.id, 'name': f'{self.build.dest}-all'})
        self.db_bad = self.env['runbot.database'].create({'build_id': self.build.id, 'name': f'{self.build.dest}-bad'})
        self.start_patcher('build_pg_cursor', 'odoo.addons.runbot.models.build.BuildResult._pg_cursor')
        self.pg_cursor_mock = self.patchers['build_pg_cursor']
        self.pg_cursor_mock.return_value.__exit__.return_value = False  # don't swallow script exceptions
        self.cr_mock = self.pg_cursor_mock.return_value.__enter__.return_value

        self.script = self.env['runbot.host.run.script'].create({
            'name': 'Reset',
            'interval_minutes': 10,
            'python_code': "cr.execute('UPDATE res_users SET active = true')\nif db_name.endswith('-bad'):\n    1 / 0",
        })

    def test_run_running_scripts(self):
        with mute_logger('odoo.addons.runbot.models.runbot'):
            self.env['runbot.runbot']._run_running_scripts(self.host)

        # executed on each running database, error on one of them is stored
        self.pg_cursor_mock.assert_has_calls([call(self.db_ok.name), call(self.db_bad.name)], any_order=True)
        self.assertIn(call('UPDATE res_users SET active = true'), self.cr_mock.execute.call_args_list)
        state = self.script.state_ids
        self.assertEqual(state.host_id, self.host)
        self.assertTrue(state.last_run)
        self.assertTrue(state.last_error.startswith(f'{self.db_bad.name}: '))
        self.assertNotIn(self.db_ok.name, state.last_error)

        # not executed again before the interval
        self.pg_cursor_mock.reset_mock()
        self.env['runbot.runbot']._run_running_scripts(self.host)
        self.pg_cursor_mock.assert_not_called()

        # scripts limited to another host are not executed
        self.script.host_ids = self.env['runbot.host'].create({'name': 'other_host'})
        state.last_run = False
        self.env['runbot.runbot']._run_running_scripts(self.host)
        self.pg_cursor_mock.assert_not_called()

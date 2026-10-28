import logging

from odoo import api, fields, models, tools
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval, test_python_expr

from ..common import ReProxy

_logger = logging.getLogger(__name__)

CODE_DEFAULT = """# Python code executed on each running build database of the host.
# Available: cr (cursor on the build database), db_name, build, _logger,
# datetime, dateutil, json, re
# Example:
# cr.execute("UPDATE res_users SET ... WHERE login = %s", ['admin'])
"""


class HostRunScript(models.Model):
    _name = 'runbot.host.run.script'
    _description = "Script to run against running builds databases"
    _inherit = 'mail.thread'

    name = fields.Char('Script name', required=True, tracking=True)
    active = fields.Boolean('Active', default=True, tracking=True)
    host_ids = fields.Many2many('runbot.host', string='Limit to hosts', help='Run on all builder hosts if empty')
    interval_minutes = fields.Integer('Interval (minutes)', default=60, required=True, tracking=True)
    python_code = fields.Text('Python code', tracking=True, default=CODE_DEFAULT)
    state_ids = fields.One2many('runbot.host.run.script.state', 'script_id', string='Executions')

    @api.constrains('python_code')
    def _check_python_code(self):
        for script in self:
            msg = test_python_expr(expr=script.python_code.strip(), mode="exec")
            if msg:
                raise ValidationError(msg)

    @api.constrains('interval_minutes')
    def _check_interval_minutes(self):
        for script in self:
            if script.interval_minutes <= 0:
                raise ValidationError('The interval must be strictly positive')

    def _make_python_ctx(self, build, db_name, cr):
        return {
            'cr': cr,
            'db_name': db_name,
            'build': build,
            '_logger': _logger,
            'datetime': tools.safe_eval.datetime,
            'dateutil': tools.safe_eval.dateutil,
            'json': tools.safe_eval.json,
            're': ReProxy,
        }

    def _run_python(self, build, db_name, cr):
        # A `run` function defined in the script works thanks to the opcodes
        # added to _SAFE_OPCODES in build_config.py
        eval_ctx = self._make_python_ctx(build, db_name, cr)
        safe_eval(self.python_code.strip(), eval_ctx, mode="exec")
        run = eval_ctx.get('run')
        if run and callable(run):
            return run()


class HostRunScriptState(models.Model):
    _name = 'runbot.host.run.script.state'
    _description = "Last execution of a host run script on a host"

    script_id = fields.Many2one('runbot.host.run.script', required=True, index=True, ondelete='cascade')
    host_id = fields.Many2one('runbot.host', required=True, ondelete='cascade')
    last_run = fields.Datetime('Last run')
    last_error = fields.Text('Last error')

    _script_host_unique = models.Constraint(
        'unique (script_id,host_id)',
        "Only one state per script and host",
    )

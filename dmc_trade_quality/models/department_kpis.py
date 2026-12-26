# Copyright 2026 Yahya alnajjar <y.alnajjar@outlook.sa>
# License AGPL-3.0 or later.
"""Read-only department indicators with exact company/source domains.

Import only from performance.py. No SQL, no sudo, no source mutations.
The catalog names current-state proxies honestly; no baseline or cost
allocation is invented from mutable operational records.
"""
from datetime import timedelta

DEPARTMENT_EXTRA_GROUPS = {
    **dict.fromkeys(('CON03', 'CON04', 'CON05'), 'project.group_project_manager'),
    **dict.fromkeys(('AST03', 'AST04', 'AST05'), 'maintenance.group_equipment_manager'),
    **dict.fromkeys(('MFG04', 'MFG05', 'MFG06'), 'mrp.group_mrp_manager'),
}

DEPARTMENT_CODES = frozenset((
    'INV08', 'INV09', 'INV10',
    'SAL07', 'SAL08', 'SAL09',
    'PUR07', 'PUR08', 'PUR09',
    'LOG06', 'LOG07', 'LOG08',
    'TRA07', 'TRA08',
    'COL10', 'COL11', 'COL12', 'COL13',
    'FIN08', 'FIN09', 'FIN10',
    'CON03', 'CON04', 'CON05',
    'AST03', 'AST04', 'AST05',
    'MFG04', 'MFG05', 'MFG06',
))

# The optional source is only queried when its module and sector are active.
def _optional_source(code):
    if code.startswith('CON'):
        return 'project.task', 'construction'
    if code.startswith('AST'):
        return 'maintenance.request', 'assets'
    if code.startswith('MFG'):
        return 'mrp.production', 'manufacturing'
    return None


def department_metric_spec(e, code):
    """(model, measured population, selected records, measure-from-community).
    Also consumed by the native dashboard drill-through actions. Dates are
    local-period UTC boundaries from the existing MetricEngine.
    """
    if code not in DEPARTMENT_CODES:
        return None
    c = e.company()
    owned = c + [('location_id.usage', '=', 'internal'), ('owner_id', '=', False)]
    positive = owned + [('quantity', '>', 0)]
    quote = c + [('state', 'in', ['draft', 'sent'])]
    purchase = c + [('state', '=', 'purchase')]
    pick = c + [('state', '=', 'done')] + e.dates('date_done', True)
    outgoing = pick + [('picking_type_code', '=', 'outgoing')]
    incoming = pick + [('picking_type_code', '=', 'incoming')]
    ar = c + [('parent_state', '=', 'posted'), ('account_id.account_type', '=', 'asset_receivable'),
              ('amount_residual', '>', 0), ('date', '<=', e.today)]
    ap = c + [('parent_state', '=', 'posted'), ('account_id.account_type', '=', 'liability_payable'),
              ('amount_residual', '<', 0), ('date', '<=', e.today)]
    tasks = c + [('project_id', '!=', False), ('state', 'not in', ['1_done', '1_canceled'])]
    due_tasks = c + [('project_id', '!=', False), ('state', '!=', '1_canceled'),
                     ('date_deadline', '!=', False)] + e.dates('date_deadline', True) + [('date_deadline', '<', e.now)]
    maintenance = c + [('archive', '=', False), ('stage_id.done', '=', False)]
    completed_maintenance = c + [('archive', '=', False), ('stage_id.done', '=', True)] + e.dates('close_date')
    manufacturing = c + [('state', 'in', ['confirmed', 'progress', 'to_close'])]
    mfg_due = c + [('state', 'in', ['confirmed', 'progress', 'to_close', 'done']),
                   ('date_deadline', '!=', False)] + e.dates('date_deadline', True) + [('date_deadline', '<', e.now)]
    table = {
        'INV08': ('stock.quant', positive+[('inventory_date', '!=', False)], [('inventory_date', '<', e.today)], False),
        'INV09': ('stock.quant', owned, [('inventory_quantity_set', '=', True)], False),
        'INV10': ('stock.quant', positive, [('reserved_quantity', '>', 0)], True),
        'SAL07': ('sale.order', quote+[('validity_date', '!=', False)], [('validity_date', '<', e.today)], False),
        'SAL08': ('sale.order', c+[('state', '=', 'sale')], [('invoice_status', '=', 'to invoice')], False),
        'SAL09': ('sale.order', quote, [('validity_date', '=', False)], True),
        'PUR07': ('purchase.order', purchase+e.dates('date_approve', True), [], True),
        'PUR08': ('purchase.order', purchase, [('invoice_status', '=', 'to invoice')], False),
        'PUR09': ('purchase.order', purchase+e.dates('date_approve', True), [('acknowledged', '=', False)], True),
        'LOG06': ('stock.picking', outgoing, [], True),
        'LOG07': ('stock.picking', incoming, [('return_id', '!=', False),
                    ('return_id.picking_type_code', '=', 'outgoing'), ('location_id.usage', '=', 'customer'),
                    ('location_dest_id.usage', 'in', ['internal', 'transit'])], False),
        'LOG08': ('stock.picking', c+[('picking_type_code', '=', 'outgoing'), ('state', 'in', ['waiting', 'confirmed', 'assigned'])],
                  [('state', 'in', ['waiting', 'confirmed'])], False),
        'TRA07': ('fleet.vehicle', c+[('active', '=', True)], [('driver_id', '=', False)], False),
        'TRA08': ('fleet.vehicle.log.services', c+[('state', 'in', ['new', 'running', 'done'])],
                  [('state', 'in', ['new', 'running'])], False),
        'COL10': ('account.move.line', ar, [('date_maturity', '<', e.today), ('date_maturity', '>=', e.today-timedelta(days=30))], False),
        'COL11': ('account.move.line', ar, [('date_maturity', '<', e.today-timedelta(days=30)),
                                            ('date_maturity', '>=', e.today-timedelta(days=60))], False),
        'COL12': ('account.move.line', ar, [('date_maturity', '<', e.today-timedelta(days=60)),
                                            ('date_maturity', '>=', e.today-timedelta(days=90))], False),
        'COL13': ('account.move.line', ar, [('date_maturity', '<', e.today-timedelta(days=90))], False),
        'FIN08': ('account.move.line', c+[('parent_state', '=', 'posted'), ('account_id.account_type', '=', 'asset_cash'),
                                          ('date', '<=', e.today)], [], True),
        'FIN09': ('account.move.line', ap, [], True),
        'FIN10': ('account.move.line', ap, [('date_maturity', '<', e.today)], False),
        'CON03': ('project.task', due_tasks, [], True),
        'CON04': ('project.task', tasks, [('user_ids', '=', False)], False),
        'CON05': ('project.task', tasks, [('date_deadline', '=', False)], True),
        'AST03': ('maintenance.request', maintenance+[('maintenance_type', '=', 'preventive'), ('schedule_end', '!=', False)],
                  [('schedule_end', '<', e.now)], False),
        'AST04': ('maintenance.request', completed_maintenance, [('maintenance_type', '=', 'preventive')], True),
        'AST05': ('maintenance.request', completed_maintenance+[('maintenance_type', '=', 'corrective')], [], True),
        'MFG04': ('mrp.production', manufacturing+[('date_deadline', '!=', False)], [('date_deadline', '<', e.now)], False),
        'MFG05': ('mrp.production', manufacturing + [('move_raw_ids', '!=', False)], [('components_availability_state', 'in', ['late', 'unavailable'])], True),
        'MFG06': ('mrp.production', mfg_due, [], True),
    }
    return table[code]


def compute_department_metric(e, code):
    # Require exact source group even if called privately from another method.
    from .performance import SourceUnavailable
    optional = _optional_source(code)
    if optional:
        e.optional_model(optional[0], DEPARTMENT_EXTRA_GROUPS[code], optional[1])
    model, base, matched, ratio = department_metric_spec(e, code)
    if code == 'MFG05':
        population = e.model(model).search_fetch(base, ['state'], limit=5001)
        if len(population) > 5000:
            raise SourceUnavailable()
        if not population:
            return None
        return 100 * sum(r.components_availability_state in ('late','unavailable') for r in population) / len(population), len(population)
    if code in ('PUR07', 'LOG06', 'AST05', 'CON03', 'MFG06'):
        fields = {
            'PUR07': ('create_date', 'date_approve'), 'LOG06': ('create_date', 'date_done'),
            'AST05': ('request_date', 'close_date'), 'CON03': ('state', 'date_end', 'date_deadline'),
            'MFG06': ('state', 'date_finished', 'date_deadline'),
        }[code]
        rows = e.model(model).search_fetch(base, list(fields), limit=10001)
        if len(rows) > 10000:
            raise SourceUnavailable()
        if not rows:
            return None
        if code in ('CON03', 'MFG06'):
            end_field = fields[1]
            done_state = '1_done' if code == 'CON03' else 'done'
            # A completed item with no completion date would poison the cohort.
            if any(row.state == done_state and not row[end_field] for row in rows):
                raise SourceUnavailable()
            n = len(rows)
            return 100 * sum(row.state == done_state and row[end_field] <= row.date_deadline for row in rows) / n, n
        factor = 1 if code == 'AST05' else 3600
        # AST05 is date-granularity elapsed calendar days, not equipment downtime.
        a, b = fields
        if any(not row[a] or not row[b] or row[b] < row[a] for row in rows):
            raise SourceUnavailable()
        if code == 'AST05':
            total = sum((row[b]-row[a]).days for row in rows)
        else:
            total = sum((row[b]-row[a]).total_seconds()/factor for row in rows)
        return total / len(rows), len(rows)
    if code in ('COL10', 'COL11', 'COL12', 'COL13', 'FIN08', 'FIN09', 'FIN10'):
        field = 'balance' if code == 'FIN08' else 'amount_residual'
        if code in ('COL10', 'COL11', 'COL12', 'COL13', 'FIN10'):
            # Unknown maturity dates make the aging population incomplete, not zero.
            if e.model(model).search_count(base+[('date_maturity', '=', False)]):
                raise SourceUnavailable()
        value, selected = e.total(model, base+matched, field)
        population = e.model(model).search_count(base) if matched else selected
        if selected > population:
            raise SourceUnavailable()
        return (-value if code in ('FIN09', 'FIN10') else value), population
    return e.population_count(model, base, matched, ratio)

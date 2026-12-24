"""The one table of the maintenance tool's areas, in the order they are registered (which is
the order of the tool's actions in ``tools/list``, the guide, the REST spec and the CLI).

Each line is one area function (backend/maintenance/mcp_tools/actions/): with a table, its
actions are the maintenance tool's ``<area>.<action>``; without, the function is one action
(``overview``, ``guide``, ``view_photo``, ``apply``, and the two graph queries). ``register``
(registry.py) reads this when the tool is registered.
"""
from backend.maintenance.mcp_tables import (
    APPROVALS, ATTACHMENTS, FAILURE_MODES, FAILURE_REPORTS, FITMENTS, GET_KINDS, ITEMS, ITEM_CLASSES, LIST_KINDS, LOCATIONS,
    MANUFACTURERS, MEASUREMENTS, PACKAGES, PARTS, POSITIONS, POSITION_MODELS, PRODUCTS, PROPOSALS, RCM, RELIABILITY,
    SIGNALS, SIGNAL_DATA, STOPS, TASKS, TOPOLOGY, VISITS, WORKSPACE, WORK_ORDERS,
)
from backend.maintenance.mcp_tools.actions.approvals import maintenance_approvals
from backend.maintenance.mcp_tools.actions.attachments import maintenance_attachments
from backend.maintenance.mcp_tools.actions.calendar import maintenance_calendar, maintenance_trade_hours
from backend.maintenance.mcp_tools.actions.jobs import maintenance_job_data, maintenance_order_views
from backend.maintenance.mcp_tools.actions.failure_modes import maintenance_failure_modes
from backend.maintenance.mcp_tools.actions.failure_reports import maintenance_failure_reports
from backend.maintenance.mcp_tools.actions.graph import maintenance_graph_query, maintenance_graph_schema
from backend.maintenance.mcp_tools.actions.item_classes import maintenance_item_classes, maintenance_manufacturers
from backend.maintenance.mcp_tools.actions.items import maintenance_items
from backend.maintenance.mcp_tools.actions.locations import maintenance_locations
from backend.maintenance.mcp_tools.actions.measurements import (
    maintenance_measurements, maintenance_progression, maintenance_signal_data, maintenance_signals,
)
from backend.maintenance.mcp_tools.actions.packages import maintenance_packages
from backend.maintenance.mcp_tools.actions.parts import maintenance_parts
from backend.maintenance.mcp_tools.actions.positions import maintenance_fitments, maintenance_positions
from backend.maintenance.mcp_tools.actions.products import maintenance_products
from backend.maintenance.mcp_tools.actions.rcm import maintenance_rcm
from backend.maintenance.mcp_tools.actions.reads import (
    maintenance_get, maintenance_guide, maintenance_list, maintenance_overview, maintenance_view_photo,
)
from backend.maintenance.mcp_tools.actions.people import maintenance_people, maintenance_people_data
from backend.maintenance.mcp_tools.actions.plans import maintenance_plan_data, maintenance_plans
from backend.maintenance.mcp_tools.actions.stores import maintenance_store_data, maintenance_stores
from backend.maintenance.mcp_tools.actions.requests import maintenance_request_data, maintenance_requests
from backend.maintenance.mcp_tools.actions.reliability import maintenance_models, maintenance_reliability
from backend.maintenance.mcp_tools.actions.stops import maintenance_stops
from backend.maintenance.mcp_tools.actions.tasks import maintenance_proposals, maintenance_tasks
from backend.maintenance.mcp_tools.actions.topology import maintenance_topology
from backend.maintenance.mcp_tools.actions.visits import maintenance_visits
from backend.maintenance.mcp_tools.actions.work_orders import maintenance_work_orders
from backend.maintenance.mcp_tools.actions.workspace import maintenance_apply, maintenance_workspace
from backend.maintenance.mcp_tools.registry import _area
from backend.maintenance.calendar_tables import CALENDAR, TRADE_HOURS
from backend.maintenance.job_tables import JOB_DATA, ORDER_VIEWS
from backend.maintenance.people_tables import PEOPLE, PEOPLE_DATA
from backend.maintenance.plan_tables import PLAN_DATA, PLANS
from backend.maintenance.request_tables import REQUEST_DATA, REQUESTS
from backend.maintenance.store_tables import STORE_DATA, STORES
from backend.maintenance.progression import PROGRESSION
from backend.mcp.server import _READ, _WRITE

AREA_FUNCTIONS = (
    # ---- reading
    _area("maintenance_overview", _READ, "Maintenance overview", maintenance_overview),
    _area("maintenance_guide", _READ, "How to use Reliafy Maintenance", maintenance_guide),
    _area("maintenance_get", _READ, "Read one maintenance record", maintenance_get, GET_KINDS, "kind"),
    _area("maintenance_list", _READ, "List maintenance records", maintenance_list, LIST_KINDS, "kind"),
    _area("maintenance_view_photo", _READ, "Look at a maintenance photo", maintenance_view_photo),
    # ---- graph queries in Cypher: only for graph_query_allowed
    _area("maintenance_graph_schema", _READ, "The maintenance graph's schema, for Cypher", maintenance_graph_schema,
          graph=True),
    _area("maintenance_graph_query", _READ, "Query the maintenance graph in Cypher", maintenance_graph_query,
          graph=True),
    # ---- building the plant
    _area("maintenance_positions", _WRITE, "Create and change positions", maintenance_positions, POSITIONS),
    _area("maintenance_fitments", _WRITE, "Fit, remove and correct items in positions", maintenance_fitments,
          FITMENTS),
    _area("maintenance_items", _WRITE, "Change items' details", maintenance_items, ITEMS),
    _area("maintenance_failure_modes", _WRITE, "Add and edit failure modes and a position's RCM",
          maintenance_failure_modes, FAILURE_MODES),
    _area("maintenance_tasks", _WRITE, "Create and change scheduled tasks", maintenance_tasks, TASKS),
    _area("maintenance_proposals", _WRITE, "Accept or reject a proposed plan change", maintenance_proposals,
          PROPOSALS),
    _area("maintenance_approvals", _WRITE, "Requests for approval", maintenance_approvals, APPROVALS),
    # ---- work
    _area("maintenance_work_orders", _WRITE, "Open, progress and close work orders", maintenance_work_orders,
          WORK_ORDERS),
    _area("maintenance_failure_reports", _WRITE, "Failure reports: from a failure to its closure",
          maintenance_failure_reports, FAILURE_REPORTS),
    _area("maintenance_products", _WRITE, "Products: design trees, and items built from them", maintenance_products,
          PRODUCTS),
    _area("maintenance_packages", _WRITE, "Work packages: tasks done on one visit", maintenance_packages, PACKAGES),
    _area("maintenance_visits", _WRITE, "Defer or skip visits, notice and working days", maintenance_visits,
          VISITS),
    _area("maintenance_stops", _WRITE, "When an asset was stopped", maintenance_stops, STOPS),
    _area("maintenance_measurements", _WRITE, "Measurement points and readings", maintenance_measurements,
          MEASUREMENTS),
    _area("maintenance_signals", _WRITE, "Signal channels: snapshots, bands and levels", maintenance_signals, SIGNALS),
    _area("maintenance_signal_data", _READ, "Read signal channels, snapshots and spectra", maintenance_signal_data,
          SIGNAL_DATA),
    _area("maintenance_locations", _WRITE, "Create and change locations", maintenance_locations, LOCATIONS),
    _area("maintenance_parts", _WRITE, "Parts catalogue, stock and parts lists", maintenance_parts, PARTS),
    # ---- closing the loop
    _area("maintenance_reliability", _WRITE, "Position class costs and non-repairable models",
          maintenance_reliability, RELIABILITY),
    _area("maintenance_models", _WRITE, "Life models on positions", maintenance_models, POSITION_MODELS),
    _area("maintenance_topology", _WRITE, "Connections, redundancy and the generated RBD", maintenance_topology,
          TOPOLOGY),
    # ---- item classes and the manufacturer register (optional)
    _area("maintenance_item_classes", _WRITE, "Item classes and conditions", maintenance_item_classes, ITEM_CLASSES),
    _area("maintenance_manufacturers", _WRITE, "The manufacturer register", maintenance_manufacturers, MANUFACTURERS),
    # ---- photos, documents and the workspace
    _area("maintenance_attachments", _WRITE, "Photos, coordinates and documents", maintenance_attachments,
          ATTACHMENTS),
    _area("maintenance_progression", _READ, "Time to the limit for a watched level", maintenance_progression,
          PROGRESSION),
    _area("maintenance_rcm", _READ, "How often to do an RCM task", maintenance_rcm, RCM),
    _area("maintenance_workspace", _WRITE, "Workspace settings and history import", maintenance_workspace, WORKSPACE),
    # ---- plans, and changes to one prepared together
    _area("maintenance_plans", _WRITE, "Maintenance plans, and drafts of changes to them", maintenance_plans, PLANS),
    _area("maintenance_plan_data", _READ, "Read maintenance plans, versions and drafts", maintenance_plan_data,
          PLAN_DATA),
    _area("maintenance_calendar", _READ, "The calendar and the hours ahead", maintenance_calendar, CALENDAR),
    _area("maintenance_trade_hours", _WRITE, "The hours each trade has", maintenance_trade_hours, TRADE_HOURS),
    # ---- who does the work
    _area("maintenance_people", _WRITE, "Who does the work, priorities, and work handed over", maintenance_people, PEOPLE),
    _area("maintenance_people_data", _READ, "The team, my work, and work orders by person", maintenance_people_data,
          PEOPLE_DATA),
    # ---- jobs on paper, and the Orders page's saved views
    _area("maintenance_job_data", _READ, "What printed jobs show, and saved views", maintenance_job_data, JOB_DATA),
    _area("maintenance_order_views", _WRITE, "The Orders page's saved views", maintenance_order_views, ORDER_VIEWS),
    _area("maintenance_requests", _WRITE, "Problems reported, and the job raised for each", maintenance_requests, REQUESTS),
    _area("maintenance_request_data", _READ, "Read the problems people have reported", maintenance_request_data,
          REQUEST_DATA),
    # ---- the stores
    _area("maintenance_stores", _WRITE, "Stock between stores, its levels, and parts on order", maintenance_stores,
          STORES),
    _area("maintenance_store_data", _READ, "Read what the stores hold, need and should buy", maintenance_store_data,
          STORE_DATA),
    # ---- many changes in one call
    _area("maintenance_apply", _WRITE, "Many maintenance changes in one call", maintenance_apply),
)

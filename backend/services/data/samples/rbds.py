"""The sample reliability block diagrams: their graphs, the list seeded, and
the availability result saved with the repairable ones."""

from __future__ import annotations

import logging

from backend.services.data.samples.owner import SAMPLE_OWNER

# The samples' one logger, under the name it has always had.
logger = logging.getLogger("backend.services.samples")


# A small but representative diagram: a controller in series with two redundant
# pumps in parallel (input -> controller -> {Pump A | Pump B} -> output). Each
# component carries an inline Weibull non-repairable model so the RBD is self-contained
# (it doesn't depend on any saved model). Shape matches what the React Flow
# builder produces, so it opens, analyses, and edits like any user diagram.
def _weibull(alpha: float, beta: float) -> dict:
    return {
        "source": "params",
        "distribution": "Weibull",
        "distribution_id": "weibull",
        "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}],
    }


def _pump_station_graph() -> dict:
    return {
        "nodes": [
            {"id": "input", "type": "input", "position": {"x": 0, "y": 120},
             "data": {"label": "Input"}},
            {"id": "controller", "type": "component", "position": {"x": 210, "y": 120},
             "data": {"label": "PLC controller", "model": _weibull(1500.0, 1.8)}},
            {"id": "pumpA", "type": "component", "position": {"x": 430, "y": 30},
             "data": {"label": "Pump A", "model": _weibull(900.0, 1.4)}},
            {"id": "pumpB", "type": "component", "position": {"x": 430, "y": 210},
             "data": {"label": "Pump B", "model": _weibull(900.0, 1.4)}},
            {"id": "output", "type": "output", "position": {"x": 650, "y": 120},
             "data": {"label": "Output"}},
        ],
        "edges": [
            {"id": "e-in-ctl", "source": "input", "target": "controller"},
            {"id": "e-ctl-a", "source": "controller", "target": "pumpA"},
            {"id": "e-ctl-b", "source": "controller", "target": "pumpB"},
            {"id": "e-a-out", "source": "pumpA", "target": "output"},
            {"id": "e-b-out", "source": "pumpB", "target": "output"},
        ],
        "unit": "Hours",
    }


# ---------------------------------------------------------------------------
# Instrument-air system: two views of one real industrial utility.
#
# Plant instrument air feeds every pneumatic valve and actuator on site, so
# the system is built with redundancy at each stage: three compressors of
# which two must run to meet demand (2-out-of-3), an air receiver, a
# desiccant dryer with a spare, and an after-filter. Both diagrams use hours.
#
#   * "design" is non-repairable (reliability over a mission): it demonstrates
#     a 2oo3 voting gate, a cold-standby dryer (the spare sits idle until the
#     duty dryer fails) and a beta-factor common-cause group on the three
#     compressors — they share suction, power and maintenance, so 10 % of
#     compressor failures are assumed to take all three out together.
#   * "availability" is repairable: every component carries a Lognormal
#     repair-time model on top of its non-repairable model, and the dryers become a
#     1-out-of-2 gate (standby isn't supported in availability mode), so the
#     result is steady-state uptime rather than a survival curve.
# ---------------------------------------------------------------------------
def _instrument_air_design_graph() -> dict:
    """Non-repairable instrument-air diagram (reliability over time).

    Intake filter, then three compressors behind a 2-out-of-3 vote, a desiccant
    dryer with one cold spare (95% chance the spare starts), the receiver and
    the distribution header. The compressors share a power feed, modelled as a
    beta-factor common-cause group (beta = 0.1).
    """
    return {'nodes': [{'id': 'input',
                'type': 'input',
                'position': {'x': 0, 'y': 180},
                'data': {'label': 'Input'}},
               {'id': 'filter',
                'type': 'component',
                'position': {'x': 220, 'y': 180},
                'data': {'label': 'Intake filter',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 30000},
                                              {'name': 'beta', 'value': 2.0}]}}},
               {'id': 'compA',
                'type': 'component',
                'position': {'x': 440, 'y': 40},
                'data': {'label': 'Compressor A',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]}}},
               {'id': 'compB',
                'type': 'component',
                'position': {'x': 440, 'y': 180},
                'data': {'label': 'Compressor B',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]}}},
               {'id': 'compC',
                'type': 'component',
                'position': {'x': 440, 'y': 320},
                'data': {'label': 'Compressor C',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]}}},
               {'id': 'vote',
                'type': 'knode',
                'position': {'x': 660, 'y': 180},
                'data': {'label': '2-out-of-3', 'n': 2, 'k': 3}},
               {'id': 'dryer',
                'type': 'standby',
                'position': {'x': 880, 'y': 180},
                'data': {'label': 'Air dryer (cold standby)',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 20000},
                                              {'name': 'beta', 'value': 1.3}]},
                         'spares': 1,
                         'cold': True,
                         'startProb': 0.95}},
               {'id': 'receiver',
                'type': 'component',
                'position': {'x': 1100, 'y': 180},
                'data': {'label': 'Receiver vessel',
                         'model': {'source': 'params',
                                   'distribution': 'Exponential',
                                   'distribution_id': 'exponential',
                                   'params': [{'name': 'failure_rate', 'value': 1e-06}]}}},
               {'id': 'header',
                'type': 'component',
                'position': {'x': 1320, 'y': 180},
                'data': {'label': 'Distribution header + PRV',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 60000},
                                              {'name': 'beta', 'value': 1.2}]}}},
               {'id': 'output',
                'type': 'output',
                'position': {'x': 1540, 'y': 180},
                'data': {'label': 'Output'}}],
     'edges': [{'id': 'e-input-filter', 'source': 'input', 'target': 'filter'},
               {'id': 'e-filter-compA', 'source': 'filter', 'target': 'compA'},
               {'id': 'e-filter-compB', 'source': 'filter', 'target': 'compB'},
               {'id': 'e-filter-compC', 'source': 'filter', 'target': 'compC'},
               {'id': 'e-compA-vote', 'source': 'compA', 'target': 'vote'},
               {'id': 'e-compB-vote', 'source': 'compB', 'target': 'vote'},
               {'id': 'e-compC-vote', 'source': 'compC', 'target': 'vote'},
               {'id': 'e-vote-dryer', 'source': 'vote', 'target': 'dryer'},
               {'id': 'e-dryer-receiver', 'source': 'dryer', 'target': 'receiver'},
               {'id': 'e-receiver-header', 'source': 'receiver', 'target': 'header'},
               {'id': 'e-header-output', 'source': 'header', 'target': 'output'}],
     'unit': 'Hours',
     'repairable': False,
     'ccf_groups': [{'members': ['compA', 'compB', 'compC'], 'beta': 0.1}]}


def _instrument_air_availability_graph() -> dict:
    """Repairable twin of the design diagram (steady-state availability).

    Same system, but every block carries a lognormal repair-time model and the
    dryers are two plain components behind a 1-out-of-2 gate, because standby
    and common-cause blocks have no availability semantics.
    """
    return {'nodes': [{'id': 'input',
                'type': 'input',
                'position': {'x': 0, 'y': 180},
                'data': {'label': 'Input'}},
               {'id': 'filter',
                'type': 'component',
                'position': {'x': 220, 'y': 180},
                'data': {'label': 'Intake filter',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 30000},
                                              {'name': 'beta', 'value': 2.0}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 0.6931},
                                               {'name': 'sigma', 'value': 0.4}]}}},
               {'id': 'compA',
                'type': 'component',
                'position': {'x': 440, 'y': 40},
                'data': {'label': 'Compressor A',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 3.1781},
                                               {'name': 'sigma', 'value': 0.6}]}}},
               {'id': 'compB',
                'type': 'component',
                'position': {'x': 440, 'y': 180},
                'data': {'label': 'Compressor B',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 3.1781},
                                               {'name': 'sigma', 'value': 0.6}]}}},
               {'id': 'compC',
                'type': 'component',
                'position': {'x': 440, 'y': 320},
                'data': {'label': 'Compressor C',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 12000},
                                              {'name': 'beta', 'value': 1.6}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 3.1781},
                                               {'name': 'sigma', 'value': 0.6}]}}},
               {'id': 'vote',
                'type': 'knode',
                'position': {'x': 660, 'y': 180},
                'data': {'label': '2-out-of-3', 'n': 2, 'k': 3}},
               {'id': 'dryerA',
                'type': 'component',
                'position': {'x': 880, 'y': 110},
                'data': {'label': 'Air dryer A',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 20000},
                                              {'name': 'beta', 'value': 1.3}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 2.4849},
                                               {'name': 'sigma', 'value': 0.5}]}}},
               {'id': 'dryerB',
                'type': 'component',
                'position': {'x': 880, 'y': 250},
                'data': {'label': 'Air dryer B',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 20000},
                                              {'name': 'beta', 'value': 1.3}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 2.4849},
                                               {'name': 'sigma', 'value': 0.5}]}}},
               {'id': 'dvote',
                'type': 'knode',
                'position': {'x': 1100, 'y': 180},
                'data': {'label': '1-out-of-2', 'n': 1, 'k': 2}},
               {'id': 'receiver',
                'type': 'component',
                'position': {'x': 1320, 'y': 180},
                'data': {'label': 'Receiver vessel',
                         'model': {'source': 'params',
                                   'distribution': 'Exponential',
                                   'distribution_id': 'exponential',
                                   'params': [{'name': 'failure_rate', 'value': 1e-06}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 3.8712},
                                               {'name': 'sigma', 'value': 0.5}]}}},
               {'id': 'header',
                'type': 'component',
                'position': {'x': 1540, 'y': 180},
                'data': {'label': 'Distribution header + PRV',
                         'model': {'source': 'params',
                                   'distribution': 'Weibull',
                                   'distribution_id': 'weibull',
                                   'params': [{'name': 'alpha', 'value': 60000},
                                              {'name': 'beta', 'value': 1.2}]},
                         'repair': {'source': 'params',
                                    'distribution': 'Lognormal',
                                    'distribution_id': 'lognormal',
                                    'params': [{'name': 'mu', 'value': 2.0794},
                                               {'name': 'sigma', 'value': 0.5}]}}},
               {'id': 'output',
                'type': 'output',
                'position': {'x': 1760, 'y': 180},
                'data': {'label': 'Output'}}],
     'edges': [{'id': 'e-input-filter', 'source': 'input', 'target': 'filter'},
               {'id': 'e-filter-compA', 'source': 'filter', 'target': 'compA'},
               {'id': 'e-filter-compB', 'source': 'filter', 'target': 'compB'},
               {'id': 'e-filter-compC', 'source': 'filter', 'target': 'compC'},
               {'id': 'e-compA-vote', 'source': 'compA', 'target': 'vote'},
               {'id': 'e-compB-vote', 'source': 'compB', 'target': 'vote'},
               {'id': 'e-compC-vote', 'source': 'compC', 'target': 'vote'},
               {'id': 'e-vote-dryerA', 'source': 'vote', 'target': 'dryerA'},
               {'id': 'e-vote-dryerB', 'source': 'vote', 'target': 'dryerB'},
               {'id': 'e-dryerA-dvote', 'source': 'dryerA', 'target': 'dvote'},
               {'id': 'e-dryerB-dvote', 'source': 'dryerB', 'target': 'dvote'},
               {'id': 'e-dvote-receiver', 'source': 'dvote', 'target': 'receiver'},
               {'id': 'e-receiver-header', 'source': 'receiver', 'target': 'header'},
               {'id': 'e-header-output', 'source': 'header', 'target': 'output'}],
     'unit': 'Hours',
     'repairable': True,
     'ccf_groups': []}


def _lognormal_repair(mu: float, sigma: float) -> dict:
    return {
        "source": "params",
        "distribution": "Lognormal",
        "distribution_id": "lognormal",
        "params": [{"name": "mu", "value": mu}, {"name": "sigma", "value": sigma}],
    }


def _solar_farm_graph() -> dict:
    """Repairable solar-farm diagram with block capacities (#122).

    Four 250 kW inverters in parallel feed a 1,000 kW step-up transformer and
    the grid connection. An inverter runs derated at 200 kW for a tenth of its
    up time (a cooling fault, say): a block with two capacity levels. Against
    a 900 kW export demand, losing one inverter costs output without taking
    the farm down, so the production availability (the share of the demand
    delivered) sits below the plain up/down availability, and the farm reports
    the energy lost over a year. Illustrative figures, in hours.
    """
    inverter_levels = [{"value": 250.0, "probability": 0.9}, {"value": 200.0, "probability": 0.1}]
    nodes = [{"id": "input", "type": "input", "position": {"x": 0, "y": 195}, "data": {"label": "Input"}}]
    for i, letter in enumerate("ABCD"):
        nodes.append({
            "id": f"inv{letter}", "type": "component", "position": {"x": 240, "y": 130 * i},
            "data": {"label": f"Inverter {letter}", "model": _weibull(15000.0, 1.2),
                     "repair": _lognormal_repair(3.746, 0.5), "capacity": inverter_levels},
        })
    nodes += [
        {"id": "transformer", "type": "component", "position": {"x": 500, "y": 195},
         "data": {"label": "Step-up transformer",
                  "model": {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
                            "params": [{"name": "failure_rate", "value": 1 / 150000}]},
                  "repair": _lognormal_repair(4.944, 0.6), "capacity": 1000.0}},
        {"id": "grid", "type": "component", "position": {"x": 740, "y": 195},
         "data": {"label": "Grid connection",
                  "model": {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
                            "params": [{"name": "failure_rate", "value": 1 / 40000}]},
                  "repair": _lognormal_repair(1.999, 0.4), "capacity": 1000.0}},
        {"id": "output", "type": "output", "position": {"x": 980, "y": 195}, "data": {"label": "Output"}},
    ]
    edges = [{"id": f"e-input-inv{c}", "source": "input", "target": f"inv{c}"} for c in "ABCD"]
    edges += [{"id": f"e-inv{c}-transformer", "source": f"inv{c}", "target": "transformer"} for c in "ABCD"]
    edges += [{"id": "e-transformer-grid", "source": "transformer", "target": "grid"},
              {"id": "e-grid-output", "source": "grid", "target": "output"}]
    return {"nodes": nodes, "edges": edges, "unit": "Hours", "repairable": True, "ccf_groups": [],
            "production": {"demand": 900.0, "unit": "kW", "period": 8760.0}}


SAMPLE_RBDS = [
    {
        "id": "sample-rbd-pump-station",
        "name": "Pump station — 1 controller, 2 pumps",
        "graph": _pump_station_graph(),
    },
    {
        "id": "sample-rbd-instrument-air-design",
        "name": "Instrument air — 2oo3 compressors, cold-standby dryer, CCF",
        "graph": _instrument_air_design_graph(),
    },
    {
        "id": "sample-rbd-instrument-air-availability",
        "name": "Instrument air — availability with repair times",
        "graph": _instrument_air_availability_graph(),
    },
    {
        "id": "sample-rbd-solar-farm",
        "name": "Solar farm — four inverters, energy lost",
        "graph": _solar_farm_graph(),
    },
]


# Sample diagrams whose (repairable) availability result is precomputed at
# seed time. Availability simulation is a paid feature, and samples are
# read-only for everyone, so every viewer is served this saved result.
SAMPLE_AVAILABILITY_RBDS = ("sample-rbd-instrument-air-availability",)

# Monte-Carlo replications for the seeded result: one batch of the run to the
# precision target (rbd_analysis._AVAIL_BATCH), which is where an interactive
# run of this sample stops — so it's the result an entitled Re-run gets, for
# ~1-2 s of CPU at startup. Runs only when the sample has no matching saved
# result (first boot, or after the sample graph changes).
SAMPLE_AVAIL_SIMS = 500


def _seed_availability_results(db) -> None:
    """Compute + save the availability result of the repairable samples when
    missing or stale (idempotent: skipped when the saved key matches)."""
    from backend.services import rbds as rbds_service  # local: avoid cycles

    for rbd_id in SAMPLE_AVAILABILITY_RBDS:
        try:
            doc = db.rbds.find_one({"_id": rbd_id})
            if doc is None or not (doc.get("graph") or {}).get("repairable"):
                continue
            # The exact figures over time (#154), saved for public links.
            models = rbds_service.model_fingerprints(db, doc["graph"], SAMPLE_OWNER)
            exact_key = rbds_service.exact_cache_key(doc["graph"], None, None, models)
            if rbds_service.cached_exact(doc, exact_key) is None:
                rbds_service.store_exact(
                    db, rbd_id, exact_key, rbds_service.analyze_exact(db, doc["graph"], SAMPLE_OWNER))
            key = rbds_service.availability_cache_key(doc["graph"], models=models)
            cached = rbds_service.cached_availability(doc, key)
            # A result saved before the precision report (#104) is re-seeded
            # once, so the showcase sample shows it.
            if cached is not None and "precision" in cached:
                continue
            result = rbds_service.analyze_graph(
                db, doc["graph"], SAMPLE_OWNER, n_simulations=SAMPLE_AVAIL_SIMS
            )
            rbds_service.store_availability(db, rbd_id, key, result, SAMPLE_OWNER)
            logger.info("Seeded availability result for sample RBD %r.", rbd_id)
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed availability for %r: %s", rbd_id, exc)

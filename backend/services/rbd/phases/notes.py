"""The limits, simulation settings and notes a phased mission's results carry."""

from __future__ import annotations

#: The most phases a mission may have.
MAX_PHASES = 50

#: Phase names are kept to this many characters.
MAX_NAME = 80

#: Simulated missions when the exact decision diagram is too large, and the
#: seed (the same figures every time for the same diagram).
SIM_MISSIONS = 20_000
SIM_SEED = 1
SIM_CONFIDENCE = 0.90  # the simulated mission reliability's interval, two-sided (backend.levels)

#: The same words as the phased-missions guide's Limits: a block keeps its model unless a phase changes it.
STRESS_NOTE = ("Each block keeps its non-repairable model through the mission unless a phase changes it (its "
               "covariate values, its starts or landings in the phase, or a life model of the phase's own), and "
               "its wear carries from the start of the first phase to the end of the last.")

#: When some blocks' covariates change from phase to phase.
PHASE_VALUES_NOTE = ("Blocks whose covariates change from phase to phase carry their age into each phase and take "
                     "that phase's values. How each one applies the change (the current value only, or wear carried "
                     "into the next phase) is said with the answer.")

#: With covariate schedules (#52): those blocks follow their schedule through
#: the phases (it is a function of mission time); the others keep one model.
SCHEDULE_NOTE = ("Blocks with a covariate schedule follow it through the mission, so their stress changes "
                 "with time as the schedule says; the other blocks keep their model unless a phase changes it.")

#: What "not needed" and "standby" mean, for the result.
NOT_NEEDED_NOTE = ("Not needed: the phase works without the block. Its clock keeps running, so if it fails then, a "
                   "later phase that needs it finds it failed. A Not needed input of a vote node is out of the vote "
                   "for the phase: the vote counts its other inputs.")

#: Why a mission's chance has no bound, or what its range is (stated on every result).
NO_BOUND_NOTE = ("No bound: the mission is worked out exactly from each block's model at its point values, so "
                 "the uncertainty in a fitted model isn't carried into it (and figures typed in have none to carry).")
STANDBY_NOTE = ("Standby: the block is idle until the phase needs it (when a block it backs up fails), then it "
                "runs to the phase's end. Idle, a cold spare neither ages nor fails. Called on, it starts with its "
                "start chance (always, unless set); one that fails to start has failed for the rest of the mission.")
MODEL_NOTE = ("A block given a life model for a phase runs on that model in the phase, its age carried in and out.")

#: A Free user's mission that can only be simulated (402, code pro_required).
MISSION_PRO_MESSAGE = ("This mission has blocks on standby whose lives don't have a constant failure rate, so it can "
                       "only be simulated, and simulations are part of Pro. Subscribe to Pro, give those blocks "
                       "exponential lives so it's worked out exactly, or download the RBD as Python and run it with "
                       "RePyability.")

ONE_SHOT_NOTE = ("One-shot blocks are called on in the first phase that needs them, each its number of times (its "
                 "chance per demand to the power of its demands). To call one on in other phases, count its demands "
                 "by phase.")
WARM_NOTE = ("Warm standby: a block given a dormancy ages and can fail while idle at that fraction of the clock "
             "(0 cold, 1 as if running).")
GUARANTEED_NOTE = ("Guaranteed working: the block runs and ages in that phase but can't fail in it (its wear is "
                   "carried on); a block that failed earlier stays failed.")


class PhaseError(ValueError):
    """A ``phases`` setting that can't be read (user-facing text)."""


AS_OF_NOW_NOTE = ("As of now: each block given an age starts the mission at that age (its reliability given it has "
                  "lasted that long), and a block marked failed is failed throughout.")

REPAIRABLE_NOTE = ("A repairable diagram's mission is its next one, with no repairs during it: each block runs on "
                   "its life to its next failure, and one that fails stays failed to the mission's end.")

"""The kinds of model a position can carry and how one came to it: the words the
rest of the position-model code shares (see position_models.py).
"""

from __future__ import annotations

#: Where a linked model lives: the saved non-repairable models (also condition and
#: life, regression and competing risks), repairable, degradation and accelerated life.
#: covariate_record: an NSWC-11 covariate model with covariates left open at the position
#: (covariate_positions.py).
MODEL_TYPES = ("model", "recurrent_model", "degradation_model", "alt_model", "rbd", "covariate_record")
#: How a model came to the position: chosen from the library, fitted from history,
#: the position class's model, copied from the product design it was built from, or a
#: Bayesian update of a baseline with its history (backend/services/bayes_life.py).
ROLES = ("assigned", "fitted", "class", "design", "bayesian", "prediction", "rbd", "library")
MAX_LINKS_EACH = 50  # models on one position
FIT_SCOPES = ("auto", "position", "class")
FIT_DISTRIBUTIONS = ("weibull", "best", "lognormal", "exponential", "gamma")

#: The evidence type an RCM decision uses for each kind of model (rcm_decisions.CHECKED_TYPES).
EVIDENCE_TYPE = {"model": "model", "degradation_model": "degradation_model"}

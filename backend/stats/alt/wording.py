"""Plain wording shared by the accelerated-life modules: numbers, warnings and SurPyval's life-model
names as the app names them."""

from __future__ import annotations

import re


def _num(v: float) -> str:
    return f"{v:g}"


def _plain_warning(text: str) -> str:
    """A SurPyval warning in the app's words (it names its own arguments)."""
    return (text.replace("method='lr'", "the likelihood-ratio method")
                .replace("method='wald'", "the Wald method")
                .replace("cb()", "the reliability bounds"))


#: SurPyval's life-model names as the app names them; ``id`` is the app's
#: life model (None: one the app doesn't offer).
_PLAIN_LIFE_MODELS = {
    "PowerExponential": ("Temperature–nonthermal", "power_exponential"),
    "DualExponential": ("Dual exponential (temp–humidity)", "dual_exponential"),
    "DualPower": ("Dual power", "dual_power"),
    "InverseExponential": ("Arrhenius", "arrhenius"),
    "Exponential": ("Arrhenius", "arrhenius"),
    "InversePower": ("Inverse power law", "inverse_power"),
    "Power": ("Inverse power law", "inverse_power"),
    "InverseEyring": ("Inverse Eyring", None),
    "Eyring": ("Eyring", "eyring"),
    "GeneralLogLinear": ("General log-linear", None),
    "Linear": ("Linear", "linear"),
}


_LIFE_MODEL_WORD = re.compile(r"\b(" + "|".join(sorted(_PLAIN_LIFE_MODELS, key=len, reverse=True)) + r")\b")


def plain_life_model(name: str) -> str:
    return _PLAIN_LIFE_MODELS.get(str(name), (str(name), None))[0]


def _plain_text(text: str) -> str:
    """SurPyval's words with the app's names for the life models."""
    return _LIFE_MODEL_WORD.sub(lambda m: plain_life_model(m.group(1)), str(text or ""))

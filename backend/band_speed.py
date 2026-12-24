"""The chance behind Nair's equal-precision band, in milliseconds.

SurPyval 0.34 finds it on a grid of times, which takes 6 seconds and more the
first time each estimate's band is drawn. This is SurPyval's own faster way (an
eigenfunction sum, by the same author, from its repository), and
:func:`install` puts it in place of the grid. The two agree to about 1e-8.

It goes once the SurPyval that Reliafy runs has it: ``test_band_speed.py``
fails then, and says so.
"""

from __future__ import annotations

import functools

import numpy as np
from scipy.linalg import eigh
from scipy.special import ndtr

# The number of basis functions of the equal precision band's expansion
# (``stays_below``): 260 move P by under 1e-13, over ranges t_U / t_L from
# 1.0001 to 1e9. SurPyval's repository uses 160, for ranges beyond those; the
# matrices are then large enough for the maths library to share between
# threads, which is slow on a busy server.
_EP_BASIS = 64

# How far from the boundary a path can start and still reach it, in units
# of sqrt(log(t_U / t_L)), its spread over the range: the chance of moving
# further is below e^-70.
_EP_REACH = 12.0


@functools.lru_cache(maxsize=4)
def _ep_basis(n: int) -> tuple:
    """What the equal precision expansion needs of its ``n`` basis
    functions f_k = (P_k - P_{k+2}) / sqrt(4 k + 6) on [-1, 1] (P the
    Legendre polynomials; 0 at both ends, their derivatives orthonormal):
    the Gauss-Legendre nodes z and w f_k(z), the same over [0, 1], and the
    integrals of f_j f_k times 1, z and z^2. One set serves every range and
    every critical value."""
    z, w = np.polynomial.legendre.leggauss(n + 3)

    def f(at: np.ndarray) -> np.ndarray:
        P = np.polynomial.legendre.legvander(at, n + 1)
        return (P[:, :-2] - P[:, 2:]) / np.sqrt(4 * np.arange(n) + 6)

    F, half = f(z), (1 + z) / 2
    weighted = F * w[:, None]
    return (
        z,
        weighted,
        half,
        f(half) * (w[:, None] / 2),
        F.T @ weighted,
        (F * z[:, None]).T @ weighted,
        (F * (z * z)[:, None]).T @ weighted,
    )


def stays_below(
    c: float, t_l: float, t_u: float, two_sided: bool = False
) -> float:
    r"""P(B(a) / sqrt(a (1 - a)) <= c for every a in [a_l, a_u]), or with
    ``two_sided`` P(\|B(a)\| / sqrt(a (1 - a)) <= c).

    With t = a / (1 - a) the standardized bridge is Y = W(t) / sqrt(t),
    in log time s = log(t / t_l) the stationary Ornstein-Uhlenbeck process
    dY = -Y / 2 ds + dW, and the boundary is constant. So over a range of
    length S = log(t_u / t_l) the chance is an eigenfunction sum,

        sum_k (integral sqrt(phi) v_k)^2 e^{-lambda_k S},

    v_k and lambda_k the solutions of -v'' / 2 + (y^2 / 8 - 1 / 4) v =
    lambda v that are 0 at the boundaries (phi the normal density; the
    generator made symmetric by v = sqrt(phi) times its eigenfunction).
    There is no step in time. They are found by Galerkin's method on
    polynomials (``_ep_basis``), whose error falls exponentially in their
    number: at c = 0 the sum is Slepian's (1962) arcsin(sqrt(t_l / t_u)) /
    pi to about 1e-14.

    One-sided, the lower end is min(c, 0) - 8.5, below which a standard
    normal has 1e-17. Over a short range only the paths that start within
    d = ``_EP_REACH`` sqrt(S) of the boundary can reach it: those below
    stay, and the sum is taken on [c - 2 d, c], over the starts in its
    upper half. Two-sided, where no path can reach both boundaries
    (c > d), it is 1 - 2 (1 - the one-sided value).
    """
    S = np.log(t_u / t_l)
    reach = _EP_REACH * np.sqrt(S)
    separate = two_sided and c > reach
    if two_sided and not separate:
        half_width, short = c, False
    else:
        half_width = (c - (min(c, 0.0) - 8.5)) / 2
        short = half_width > reach
        half_width = min(half_width, reach)
    mid = c - half_width
    z, weighted, z_up, weighted_up, one, first, second = _ep_basis(_EP_BASIS)

    def starts(at: np.ndarray, basis: np.ndarray) -> np.ndarray:
        """The integrals of sqrt(phi) times the basis functions."""
        y = mid + half_width * at
        return half_width * (
            (np.exp(-(y**2) / 4) / (2 * np.pi) ** 0.25) @ basis
        )

    # The energy with 1 / 4 added, which is positive definite and near a
    # multiple of the identity: its eigenvalues against the mass matrix,
    # inverted, are 1 / (lambda + 1 / 4), accurate where they matter.
    energy = (half_width / 8) * (
        mid**2 * one + 2 * mid * half_width * first + half_width**2 * second
    )
    energy[np.diag_indices_from(energy)] += 0.5 / half_width
    nu, v = eigh(half_width * one, energy)
    # The terms that are not 0 in double precision
    kept = nu > S / 700
    nu, v = nu[kept], v[:, kept]
    ends = starts(z, weighted) @ v
    begins = starts(z_up, weighted_up) @ v if short else ends
    p = float(np.sum(begins * ends / nu * np.exp(-S * (1 / nu - 0.25))))
    if short:
        p += float(ndtr(mid))
    return 2.0 * p - 1.0 if separate else p


def needed() -> bool:
    """Whether this SurPyval still finds the chance on the grid."""
    from surpyval.univariate.nonparametric import _bands

    return hasattr(_bands, "_EP_SPACING")


def install() -> None:
    """Have SurPyval's bands use :func:`stays_below`, where it's still needed."""
    from surpyval.univariate.nonparametric import _bands

    if needed():
        _bands._equal_precision_stays_below = stays_below

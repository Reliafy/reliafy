"""Subscribing to Pro on Stripe: the Stripe client, the user's Stripe
customer, the plans a subscription can be on, starting (or switching) a
subscription, and what happens when someone becomes Pro.

Used by the billing API (``backend.routers.billing``) and the MCP
``upgrade_link`` tool, so it holds no HTTP code: each call answers
``(status, payload)``."""

from __future__ import annotations

import logging

from backend import config
from backend.services import billing as billing_service
from backend.services import lifecycle_emails
from backend.services import mcp_switch

logger = logging.getLogger(__name__)

# Shown when a Stripe call fails; Stripe's own message is logged, not returned.
_PAYMENT_ERROR = "The payment provider couldn't complete this request. Please try again in a moment."


def _stripe():
    """Return the configured stripe module, or None if no key is set."""
    if not config.STRIPE_API_KEY:
        return None
    import stripe

    stripe.api_key = config.STRIPE_API_KEY
    return stripe


def _customer(stripe, session, user) -> str:
    """Reuse or create the user's Stripe customer id."""
    acct = billing_service.account(session, user["uid"])
    if acct.get("stripe_customer_id"):
        return acct["stripe_customer_id"]
    # Only pass an email Stripe will accept (e.g. the single-user mode's
    # "dev@local" has no domain dot) — an odd email shouldn't block checkout.
    email = user.get("email") or None
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        email = None
    cust = stripe.Customer.create(
        email=email,
        metadata={"uid": user["uid"]},
    )
    billing_service.set_customer(session, user["uid"], cust.id)
    return cust.id


# Paid plans a subscription can be on (the retired Agent plan included, so
# existing subscriptions keep working) vs the ones that can be bought.
_PLAN_NAMES = {"pro": "Pro", "agent": "Agent"}
_SOLD_PLANS = {"pro"}
AGENT_RETIRED = "The Agent plan has been retired; MCP is now part of Pro."


def start_subscription(session, user: dict, plan: str, base: str, *, allow_switch: bool = True) -> tuple[int, dict]:
    """(status, payload) for subscribing ``user`` to ``plan`` (only 'pro' is
    sold): a Stripe Checkout ``url`` for someone not yet on a paid plan, or —
    with ``allow_switch`` — an in-place switch for a grandfathered Agent
    subscriber.

    Without ``allow_switch`` (the MCP ``upgrade_link`` tool: an agent must
    never move a paying subscriber by itself) a switch answers 409 with the
    billing page, where the person confirms it."""
    plan = (plan or "pro").strip().lower()
    if plan == "agent":
        return 410, {"detail": AGENT_RETIRED}
    if plan not in _SOLD_PLANS:
        return 400, {"detail": "Unknown plan."}
    stripe = _stripe()
    price = config.STRIPE_PRO_PRICE_ID
    if stripe is None or not price:
        return 503, {"detail": f"The {_PLAN_NAMES[plan]} plan is not configured."}
    acct = billing_service.account(session, user["uid"])
    if acct["active_plan"] == plan:
        return 409, {"detail": f"You're already on {_PLAN_NAMES[plan]}."}
    if acct["active_plan"] in _PLAN_NAMES:
        if not allow_switch:
            return 409, {"detail": f"Change plans on the billing page: {base}billing", "url": f"{base}billing"}
        return _switch_plan(stripe, session, user, acct, plan, price, base)
    try:
        cs = stripe.checkout.Session.create(
            mode="subscription",
            customer=_customer(stripe, session, user),
            client_reference_id=user["uid"],
            line_items=[{"price": price, "quantity": 1}],
            metadata={"uid": user["uid"], "kind": plan},
            success_url=f"{base}billing?status=success",
            cancel_url=f"{base}billing?status=cancel",
        )
    except Exception:  # noqa: BLE001
        logger.exception("Stripe subscribe failed")
        return 502, {"detail": _PAYMENT_ERROR}
    return 200, {"url": cs.url}


def _switch_plan(stripe, session, user, acct, plan: str, price: str, base: str) -> tuple[int, dict]:
    """Move a grandfathered Agent subscriber to Pro on their existing subscription."""
    sub_id = acct.get("stripe_subscription_id")
    if not sub_id:
        # Subscribed before subscription ids were recorded: let Stripe's portal
        # do the switch rather than guess which subscription to change.
        return 409, {"detail": "Change plans from Manage subscription on the billing page."}
    try:
        sub = stripe.Subscription.retrieve(sub_id)
        item_id = sub["items"]["data"][0]["id"]
        stripe.Subscription.modify(
            sub_id,
            items=[{"id": item_id, "price": price}],
            proration_behavior="create_prorations",
            metadata={"uid": user["uid"], "kind": plan},
        )
    except Exception:  # noqa: BLE001
        logger.exception("Stripe plan switch failed")
        return 502, {"detail": _PAYMENT_ERROR}
    # The customer.subscription.updated webhook confirms this; set it now so
    # the page the user returns to already shows the new plan.
    was = billing_service.set_plan(session, user["uid"], plan, until=None, subscription_id=sub_id)
    _on_paid_plan(session, user["uid"], was, plan)
    return 200, {"url": f"{base}billing?status=success", "switched": True}


def _on_paid_plan(session, uid: str, was: str, plan: str) -> None:
    """A user who has just become Pro (not a renewal, a replay or a plan
    already held) turns the MCP connector on if it's off — MCP is part of
    Pro — and gets the welcome-to-Pro email (once per account, ever; sent
    off the request thread). Never fails the webhook."""
    if plan != "pro" or was == "pro":
        return
    try:
        mcp_switch.turn_on_for_first_pro(session, uid)
    except Exception:  # noqa: BLE001
        logger.exception("Couldn't turn the MCP connector on for a new Pro subscriber")
    try:
        lifecycle_emails.maybe_send_pro_welcome(session, uid)
    except Exception:  # noqa: BLE001
        logger.exception("Couldn't start the Pro welcome email")

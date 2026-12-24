"""The maintenance tool's actions on requests (work_requests.py): what each takes, and its text. Kept beside the
other areas' tables (mcp_tables.py), which reads them from here."""

from __future__ import annotations

REQUESTS: dict[str, tuple[str, str, str]] = {
    "make": ("words", "key on_id priority", """Report a problem for whoever plans the work: words, what's wrong; on_id, the
        position, item or location it's about; priority urgent, high, normal (left out) or low. key: any id you make
        up (8 to 100 characters), so sending it again gives the same request, not a second. Photos and sound: the
        field-report routes (REST: /api/v1/maintenance/captures/{id}/media), as a request is a field report."""),
    "raise_job": ("request_id", "title notes on_id priority due people", """Raise the corrective work order a request asks
        for. Left out, its title, notes, asset and priority come from the request; its photos go with it, and each
        links to the other. people as people.assign takes them. Asked again, the first job is given back
        (already_raised). It needs on_id when the request names no asset. An approval rule may hold it."""),
    "link": ("request_id work_order_id", "", """The request is about a work order that's open already (request_data.already
        finds them): what it says is added to the work order's notes, with its photos."""),
    "decline": ("request_id reason", "", """Say no to a request. Whoever made it reads the reason."""),
    "reopen": ("request_id", "", """Put a request back with the new ones: declined, linked to the wrong work order, or
        its work order cancelled."""),
}

REQUEST_DATA: dict[str, tuple[str, str, str]] = {
    "list": ("", "state on_id limit", """Requests, newest and most urgent first, with counts: state new, taken_up (on a
        work order, or marked read or done) or declined; on_id: about one asset or place."""),
    "get": ("request_id", "", """One request: all it says, its photos, and what became of it."""),
    "already": ("on_id", "", """What's open on an asset or place already: its work orders, those on what's inside it, and
        the requests waiting. Look before making one."""),
    "mine": ("", "", """What I reported, and what became of each: waiting, its work order, or why it was declined."""),
}

#: Not in the maintenance tool's listing (its action list is full): guide topic run names them.
GUIDE_ONLY = frozenset({*(f"requests.{name}" for name in REQUESTS), *(f"request_data.{name}" for name in REQUEST_DATA)})
#: What a request says is kept outside the event log, so making one isn't tried on a copy.
NOT_IN_A_BATCH = frozenset({"requests.make"})
#: Refused while work orders are turned off. The rest carries on: a problem can still be reported, and declined.
WORK_MANAGEMENT = frozenset({"requests.raise_job", "requests.link"})
#: How a batch undoes the work order it raised.
CREATES = {"requests.raise_job": ("work_orders.cancel", "work_order_id")}

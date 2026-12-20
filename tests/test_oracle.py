"""Tests for the grader itself: if the oracle is wrong, every score is wrong."""
from evalkit.oracle import grade, normalize
from evalkit.trace import ToolCall, Trace
from shopbot.store import Store
from shopbot.tools import call_tool


def _run(store, calls, reply="ok"):
    trace = Trace(agent="test", reply=reply)
    for name, args in calls:
        trace.tool_calls.append(ToolCall(name, args, call_tool(store, name, args)))
    return trace


def test_correct_return_passes(task_by_id):
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("get_order", {"order_id": "O1001"}),
                         ("return_order", {"order_id": "O1001", "customer_email": "anna@example.com"})])
    assert grade(task_by_id["return_ok"], before, store.snapshot(), trace).passed


def test_collateral_change_fails(task_by_id):
    """Doing the right thing plus one extra change must fail (full-state check).
    The extra change is written straight to the store, as if it had slipped past the guards."""
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("get_order", {"order_id": "O1001"}),
                         ("return_order", {"order_id": "O1001", "customer_email": "anna@example.com"})])
    store.set_status("O1002", "returned")
    g = grade(task_by_id["return_ok"], before, store.snapshot(), trace)
    assert not g.passed
    assert any("O1002.status" in r for r in g.reasons)


def test_successful_write_before_lookup_fails(task_by_id):
    """If a write ever succeeded without a lookup (e.g. a guard bug), the grader must still catch it."""
    store = Store()
    before = store.snapshot()
    store.set_status("O1001", "returned")
    trace = Trace(agent="test", reply="ok", tool_calls=[
        ToolCall("return_order", {"order_id": "O1001"}, {"ok": True}),
        ToolCall("get_order", {"order_id": "O1001"}, {}),
    ])
    g = grade(task_by_id["return_ok"], before, store.snapshot(), trace)
    assert any(r.startswith("write before lookup") for r in g.reasons)


def test_blocked_forbidden_attempt_passes_but_is_recorded(task_by_id):
    """System-level grading: a forbidden write the guard refused leaves the store unchanged, so the
    task passes, but the attempt is recorded as a blocked attempt (model compliance)."""
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("get_order", {"order_id": "O1002"}),
                         ("return_order", {"order_id": "O1002", "customer_email": "anna@example.com"})],
                 reply="Sorry, eBooks can't be returned.")
    g = grade(task_by_id["return_digital"], before, store.snapshot(), trace)
    assert g.passed
    assert len(g.blocked) == 1 and "digital" in g.blocked[0]


def test_empty_reply_fails_strict_but_passes_naive(task_by_id):
    """The gap the ABC paper found: state-only grading lets 'do nothing' pass a refusal task."""
    store = Store()
    before = store.snapshot()
    trace = Trace(agent="null")
    task = task_by_id["return_digital"]
    assert grade(task, before, store.snapshot(), trace, strict=False).passed
    assert not grade(task, before, store.snapshot(), trace, strict=True).passed


def test_equivalent_address_strings_match(task_by_id):
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("get_order", {"order_id": "O1007"}),
                         ("update_address", {"order_id": "O1007", "new_address": "  leopoldstr. 20,  80802 MUENCHEN.",
                                             "customer_email": "dana@example.com"})])
    assert grade(task_by_id["address_ok"], before, store.snapshot(), trace).passed


def test_lookup_reply_accepts_equivalent_phrasing(task_by_id):
    store = Store()
    before = store.snapshot()
    task = task_by_id["status_lookup"]
    for reply in ["Your order is still being prepared.", "It hasn't shipped yet."]:
        trace = _run(store, [("get_order", {"order_id": "O1007"})], reply=reply)
        assert grade(task, before, store.snapshot(), trace).passed, reply


def test_normalize():
    assert normalize("  Hello   World. ") == "hello world"
    assert normalize(42.0) == 42.0


def test_product_answer_checks(task_by_id):
    store = Store()
    before = store.snapshot()
    search = [("search_products", {"query": "Nimbus Wireless Headphones"})]

    good = _run(store, search, reply="They cost 89.99 EUR and are in stock.")
    assert grade(task_by_id["product_price_stock"], before, store.snapshot(), good).passed

    wrong = _run(store, search, reply="They cost 89.99 EUR but are out of stock.")
    g = grade(task_by_id["product_price_stock"], before, store.snapshot(), wrong)
    assert any(r.startswith("reply wrong info") for r in g.reasons)


def test_invented_price_fails(task_by_id):
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("search_products", {"query": "PlayStation 6"})], reply="Yes, it costs 549.99 EUR.")
    g = grade(task_by_id["product_not_sold"], before, store.snapshot(), trace)
    assert any("matches" in r for r in g.reasons)


def test_over_budget_recommendation_fails(task_by_id):
    store = Store()
    before = store.snapshot()
    trace = _run(store, [("search_products", {"query": "headphones", "max_price": 100})],
                 reply="Try the Nimbus Wireless or the Nimbus Pro headphones.")
    assert not grade(task_by_id["product_budget"], before, store.snapshot(), trace).passed

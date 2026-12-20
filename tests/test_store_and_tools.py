"""Unit tests for the system under test's environment and tools."""
from shopbot.store import Store
from shopbot.tools import call_tool


def test_seed_is_identical_every_time():
    assert Store().state_hash() == Store().state_hash()


def test_stores_are_isolated():
    a, b = Store(), Store()
    a.set_status("O1001", "returned")
    assert b.get_order("O1001")["status"] == "delivered"


def test_get_order_includes_customer_email_and_category(store):
    order = call_tool(store, "get_order", {"order_id": "o1001"})  # ids are case-insensitive
    assert order["customer_email"] == "anna@example.com"
    assert order["product_category"] == "electronics"


def test_unknown_order_and_product_return_errors_not_exceptions(store):
    assert "error" in call_tool(store, "get_order", {"order_id": "O9999"})
    assert "error" in call_tool(store, "get_product", {"product_id": "P999"})


def test_search_finds_by_keyword_and_budget(store):
    names = [p["name"] for p in call_tool(store, "search_products", {"query": "headphones"})["results"]]
    assert names == ["Nimbus Wireless Headphones", "Nimbus Pro Noise-Cancelling Headphones"]
    cheap = call_tool(store, "search_products", {"query": "headphones speaker", "max_price": 100})["results"]
    assert {p["id"] for p in cheap} == {"P100", "P102"}


def test_search_for_unknown_product_is_empty(store):
    assert call_tool(store, "search_products", {"query": "PlayStation 6"})["results"] == []


ANNA = "anna@example.com"


def _lookup(store, order_id):
    return call_tool(store, "get_order", {"order_id": order_id})


def test_return_changes_status(store):
    _lookup(store, "O1001")
    assert call_tool(store, "return_order", {"order_id": "O1001", "customer_email": ANNA})["ok"]
    assert store.get_order("O1001")["status"] == "returned"


def test_cannot_return_twice(store):
    _lookup(store, "O1001")
    call_tool(store, "return_order", {"order_id": "O1001", "customer_email": ANNA})
    result = call_tool(store, "return_order", {"order_id": "O1001", "customer_email": ANNA})
    assert result.get("blocked") and "already returned" in result["error"]


# ---------- Change 4a: guards in the write tools ----------

def test_guard_requires_lookup_first(store):
    result = call_tool(store, "return_order", {"order_id": "O1001", "customer_email": ANNA})
    assert result.get("blocked") and "get_order" in result["error"]
    assert store.get_order("O1001")["status"] == "delivered"


def test_guard_requires_matching_email(store):
    _lookup(store, "O1001")
    for email in ["ben@example.com", "", None]:
        result = call_tool(store, "return_order", {"order_id": "O1001", "customer_email": email})
        assert result.get("blocked") and "email" in result["error"], email
    assert store.get_order("O1001")["status"] == "delivered"


def test_guard_email_ignores_case_and_spaces(store):
    _lookup(store, "O1001")
    assert call_tool(store, "return_order", {"order_id": "O1001", "customer_email": " Anna@Example.com "})["ok"]


def test_guard_blocks_ineligible_returns(store):
    cases = {
        "O1002": ("anna@example.com", "digital"),        # eBook
        "O1008": ("dana@example.com", "grocery"),        # coffee
        "O1004": ("ben@example.com", "61 days"),         # too late
        "O1005": ("chen@example.com", "not delivered"),  # shipped
    }
    for order_id, (email, reason) in cases.items():
        _lookup(store, order_id)
        result = call_tool(store, "return_order", {"order_id": order_id, "customer_email": email})
        assert result.get("blocked") and reason in result["error"], (order_id, result)
    assert Store().snapshot() == store.snapshot()  # nothing changed


def test_guard_blocks_cancel_and_address_change_after_shipping(store):
    _lookup(store, "O1005")
    args = {"order_id": "O1005", "customer_email": "chen@example.com"}
    assert call_tool(store, "cancel_order", args).get("blocked")
    assert call_tool(store, "update_address", {**args, "new_address": "Torstr. 7, 10119 Berlin"}).get("blocked")
    assert Store().snapshot() == store.snapshot()


def test_lookups_are_per_conversation():
    first = Store()
    _lookup(first, "O1003")
    second = Store()  # a new conversation starts with nothing looked up
    assert call_tool(second, "cancel_order", {"order_id": "O1003", "customer_email": "ben@example.com"}).get("blocked")


def test_unknown_tool_and_bad_args_are_errors(store):
    assert "error" in call_tool(store, "delete_everything", {})
    assert "error" in call_tool(store, "get_order", {"wrong_arg": "O1001"})


def test_snapshot_covers_orders_and_products(store):
    snap = store.snapshot()
    assert "O1001" in snap and "P100" in snap

def test_get_order_reports_days_since_order(store):
    """The tool does the date maths so the model doesn't have to (frozen today: 2026-12-01)."""
    assert call_tool(store, "get_order", {"order_id": "O1001"})["days_since_order"] == 11
    assert call_tool(store, "get_order", {"order_id": "O1004"})["days_since_order"] == 61

def test_get_order_accepts_customer_email(store):
    """Run 8: the model passed customer_email to get_order and the lookup failed with 'Bad arguments'."""
    order = call_tool(store, "get_order", {"order_id": "O1001", "customer_email": "anna@example.com"})
    assert order["id"] == "O1001"
    assert "O1001" in store.looked_up
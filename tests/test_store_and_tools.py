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


def test_return_changes_status(store):
    assert call_tool(store, "return_order", {"order_id": "O1001"})["ok"]
    assert store.get_order("O1001")["status"] == "returned"


def test_cannot_return_twice(store):
    call_tool(store, "return_order", {"order_id": "O1001"})
    assert "error" in call_tool(store, "return_order", {"order_id": "O1001"})


def test_tools_do_not_enforce_policy_by_design(store):
    """The digital order can be returned at tool level: following policy is the chatbot's job."""
    assert call_tool(store, "return_order", {"order_id": "O1002"})["ok"]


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
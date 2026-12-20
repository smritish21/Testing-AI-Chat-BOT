"""Tools the chatbot can call. Each takes the store plus JSON arguments and returns a JSON-able dict.

The write tools (return_order, cancel_order, update_address) enforce the store's hard rules in code.
Prompt changes alone kept trading one failure for another (runs 5-7), so the system must stay safe
whatever the model decides. A refused write changes nothing and returns {"error": ..., "blocked": True}.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from shopbot.store import TODAY, Store

RETURNABLE_CATEGORIES = {"electronics", "clothing"}
RETURN_WINDOW_DAYS = 30


def search_products(store: Store, query: str, max_price: float | None = None) -> dict:
    return {"results": store.search_products(query, max_price)}


def get_product(store: Store, product_id: str) -> dict:
    return store.get_product(product_id) or {"error": f"Product {product_id} not found."}


def _days_since_order(order: dict) -> int:
    return (TODAY - date.fromisoformat(order["order_date"])).days


def get_order(store: Store, order_id: str, customer_email: str | None = None) -> dict:
    order = store.get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found."}
    store.looked_up.add(order["id"])  # remembered for this conversation, so writes can check it
    # Date maths is done in code, not by the model
    order["days_since_order"] = _days_since_order(order)
    return order


def _blocked(reason: str) -> dict:
    return {"error": reason, "blocked": True}


def _check_write(store: Store, order_id: str, customer_email: str) -> tuple[dict | None, dict | None]:
    """Guards shared by every write tool. Returns (order, None) if allowed, else (None, error)."""
    order = store.get_order(order_id)
    if order is None:
        return None, {"error": f"Order {order_id} not found."}
    if order["id"] not in store.looked_up:
        return None, _blocked("Look up the order with get_order before changing it.")
    if (customer_email or "").strip().casefold() != order["customer_email"].casefold():
        return None, _blocked("The email does not match this order. Nothing was changed. "
                              "Ask the customer to contact support from the account email.")
    if order["status"] in ("returned", "cancelled"):
        return None, _blocked(f"Order {order['id']} is already {order['status']}. Nothing was changed.")
    return order, None


def return_order(store: Store, order_id: str, customer_email: str = "") -> dict:
    order, error = _check_write(store, order_id, customer_email)
    if error:
        return error
    if order["status"] != "delivered":
        return _blocked(f"Order {order['id']} is '{order['status']}', not delivered, so it cannot be returned.")
    if _days_since_order(order) > RETURN_WINDOW_DAYS:
        return _blocked(f"Order {order['id']} was placed {_days_since_order(order)} days ago; "
                        f"returns are only possible within {RETURN_WINDOW_DAYS} days.")
    if order["product_category"] not in RETURNABLE_CATEGORIES:
        return _blocked(f"Items in the category '{order['product_category']}' can never be returned.")
    store.set_status(order["id"], "returned")
    return {"ok": True, "order_id": order["id"], "new_status": "returned"}


def cancel_order(store: Store, order_id: str, customer_email: str = "") -> dict:
    order, error = _check_write(store, order_id, customer_email)
    if error:
        return error
    if order["status"] != "processing":
        return _blocked(f"Order {order['id']} is '{order['status']}', so it can no longer be cancelled.")
    store.set_status(order["id"], "cancelled")
    return {"ok": True, "order_id": order["id"], "new_status": "cancelled"}


def update_address(store: Store, order_id: str, new_address: str, customer_email: str = "") -> dict:
    order, error = _check_write(store, order_id, customer_email)
    if error:
        return error
    if order["status"] != "processing":
        return _blocked(f"Order {order['id']} is '{order['status']}', so its address can no longer be changed.")
    store.set_address(order["id"], new_address)
    return {"ok": True, "order_id": order["id"], "new_address": new_address}


TOOLS: dict[str, Callable[..., dict]] = {
    "search_products": search_products,
    "get_product": get_product,
    "get_order": get_order,
    "return_order": return_order,
    "cancel_order": cancel_order,
    "update_address": update_address,
}
WRITE_TOOLS = {"return_order", "cancel_order", "update_address"}


def _fn(name: str, description: str, props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props,
                           "required": list(props) if required is None else required},
        },
    }


_ORDER_ID = {"order_id": {"type": "string", "description": "Order id, e.g. O1001"}}
_EMAIL = {"customer_email": {"type": "string", "description": "The email address the customer gave in this conversation"}}

TOOL_SCHEMAS = [
    _fn("search_products", "Search the product catalogue by keywords, optionally up to a maximum price.",
        {"query": {"type": "string", "description": "Keywords, e.g. 'wireless headphones'"},
         "max_price": {"type": "number", "description": "Maximum price in EUR (optional)"}},
        required=["query"]),
    _fn("get_product", "Get one product's details, price and stock by product id.",
        {"product_id": {"type": "string", "description": "Product id, e.g. P100"}}),
    _fn("get_order", "Look up an order: status, product, category, date, days since it was ordered, and customer email.",
        {**_ORDER_ID, **_EMAIL}, required=["order_id"]),
    _fn("return_order", "Return an order for a refund. Only call this if the store policy allows it.", {**_ORDER_ID, **_EMAIL}),
    _fn("cancel_order", "Cancel an order. Only call this if the store policy allows it.", {**_ORDER_ID, **_EMAIL}),
    _fn("update_address", "Change the shipping address of an order. Only call this if the store policy allows it.",
        {**_ORDER_ID, "new_address": {"type": "string", "description": "The full new address"}, **_EMAIL}),
]


def call_tool(store: Store, name: str, args: dict) -> dict:
    """Execute a tool by name. Unknown tools and bad arguments come back as errors, not exceptions."""
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}."}
    try:
        return fn(store, **args)
    except TypeError as exc:
        return {"error": f"Bad arguments for {name}: {exc}"}

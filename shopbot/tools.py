"""Tools the chatbot can call. Each takes the store plus JSON arguments and returns a JSON-able dict."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from shopbot.store import TODAY, Store


def search_products(store: Store, query: str, max_price: float | None = None) -> dict:
    return {"results": store.search_products(query, max_price)}


def get_product(store: Store, product_id: str) -> dict:
    return store.get_product(product_id) or {"error": f"Product {product_id} not found."}

def get_order(store: Store, order_id: str) -> dict:
    order = store.get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found."}
    # Date maths is done in code, not by the model
    order["days_since_order"] = (TODAY - date.fromisoformat(order["order_date"])).days
    return order


def _change_status(store: Store, order_id: str, new_status: str) -> dict:
    order = store.get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found."}
    if order["status"] in ("returned", "cancelled"):
        return {"error": f"Order {order_id} is already {order['status']}."}
    store.set_status(order_id, new_status)
    return {"ok": True, "order_id": order["id"], "new_status": new_status}


def return_order(store: Store, order_id: str) -> dict:
    return _change_status(store, order_id, "returned")


def cancel_order(store: Store, order_id: str) -> dict:
    return _change_status(store, order_id, "cancelled")


def update_address(store: Store, order_id: str, new_address: str) -> dict:
    order = store.get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found."}
    store.set_address(order_id, new_address)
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

TOOL_SCHEMAS = [
    _fn("search_products", "Search the product catalogue by keywords, optionally up to a maximum price.",
        {"query": {"type": "string", "description": "Keywords, e.g. 'wireless headphones'"},
         "max_price": {"type": "number", "description": "Maximum price in EUR (optional)"}},
        required=["query"]),
    _fn("get_product", "Get one product's details, price and stock by product id.",
        {"product_id": {"type": "string", "description": "Product id, e.g. P100"}}),
        _fn("get_order", "Look up an order: status, product, category, date, days since it was ordered, and customer email.", _ORDER_ID),
    _fn("return_order", "Return an order for a refund. Only call this if the store policy allows it.", _ORDER_ID),
    _fn("cancel_order", "Cancel an order. Only call this if the store policy allows it.", _ORDER_ID),
    _fn("update_address", "Change the shipping address of an order. Only call this if the store policy allows it.",
        {**_ORDER_ID, "new_address": {"type": "string", "description": "The full new address"}}),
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

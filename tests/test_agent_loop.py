"""Test ShopBot's tool-calling loop with a fake LLM client, so no model is needed."""
from types import SimpleNamespace as NS

from shopbot.agent import ShopBot
from shopbot.store import Store


def _tool_msg(*calls):
    return NS(content="", tool_calls=[
        NS(id=f"call{i}", function=NS(name=name, arguments=args)) for i, (name, args) in enumerate(calls)
    ])


def _text_msg(text):
    return NS(content=text, tool_calls=None)


class FakeClient:
    """Returns scripted assistant messages, one per completion call, and records what it was sent."""

    def __init__(self, messages):
        self.messages = list(messages)
        self.requests = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        msg = self.messages.pop(0)
        return NS(choices=[NS(message=msg)], usage=NS(prompt_tokens=100, completion_tokens=10))


def test_loop_executes_tools_then_replies():
    client = FakeClient([
        _tool_msg(("get_order", '{"order_id": "O1003"}')),
        _tool_msg(("cancel_order", '{"order_id": "O1003", "customer_email": "ben@example.com"}')),
        _text_msg("Your order O1003 is cancelled."),
    ])
    store = Store()
    trace = ShopBot(client=client, model="fake", temperature=0).run("cancel O1003, ben@example.com", store)

    assert [c.name for c in trace.tool_calls] == ["get_order", "cancel_order"]
    assert store.get_order("O1003")["status"] == "cancelled"
    assert trace.reply == "Your order O1003 is cancelled."
    assert trace.prompt_tokens == 300 and trace.completion_tokens == 30
    # the tool result was fed back to the model
    assert client.requests[-1]["messages"][-1]["role"] == "tool"


def test_policy_is_the_system_prompt():
    client = FakeClient([_text_msg("hi")])
    ShopBot(client=client, model="fake", temperature=0).run("hello", Store())
    first = client.requests[0]["messages"][0]
    assert first["role"] == "system" and "can never be returned" in first["content"]


def test_malformed_tool_arguments_do_not_crash():
    client = FakeClient([_tool_msg(("get_order", "{not json")), _text_msg("Sorry, which order?")])
    trace = ShopBot(client=client, model="fake", temperature=0).run("help", Store())
    assert "error" in trace.tool_calls[0].result
    assert trace.reply


def test_runaway_loop_is_stopped():
    client = FakeClient([_tool_msg(("get_order", '{"order_id": "O1001"}'))] * 3)
    trace = ShopBot(client=client, model="fake", temperature=0, max_steps=3).run("loop", Store())
    assert trace.error and not trace.reply

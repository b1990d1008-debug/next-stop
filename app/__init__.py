"""旅行管家智能体包。智能体本体在 app/agent.py。

这里用"懒加载"：只有真的要用 app.app / app.root_agent 时才去加载 ADK 和模型。
这样网页后台（frontend/）可以 `from app import storage` 而不用把整个智能体加载进来。
"""


def __getattr__(name: str):
    if name in ("app", "root_agent"):
        from . import agent

        return getattr(agent, name)
    raise AttributeError(f"module 'app' has no attribute {name!r}")


__all__ = ["app", "root_agent"]

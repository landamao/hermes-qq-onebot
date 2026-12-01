"""Fixtures for the hermes-qq-onebot tests.

The plugin imports Hermes (``gateway``, ``tools``), so the suite runs on the interpreter Hermes runs
on, plus pytest and pytest-asyncio. From the plugin directory, without touching that environment::

    uv run --no-project --python <hermes venv python> --with pytest --with pytest-asyncio pytest

Use the ``pytest`` entry point, not ``python -m pytest``: ``-m`` puts the plugin directory on
``sys.path``, and its ``utils.py`` then shadows Hermes' top-level ``utils`` module.

Every test gets a throwaway HERMES_HOME and temp dir, no NAPCAT_* or proxy variables from the
caller's shell, no terminal on stdin, and a plugin directory without a ``config.yaml``.
"""
from __future__ import annotations

import importlib.util
import io
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest

from onebot_fakes import GROUP, USER, FakeNapCat, async_wait_until, server_port

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "hermes_qq_onebot"


def _load_plugin_package():
    """Import the plugin directory (its name has dashes) as the package ``hermes_qq_onebot``."""
    spec = importlib.util.spec_from_file_location(
        PACKAGE, PLUGIN_ROOT / "__init__.py", submodule_search_locations=[str(PLUGIN_ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)


_load_plugin_package()


class _CollectPluginRootAsDirectory:
    """pytest sets up a directory holding ``__init__.py`` as a package by importing that file under
    the directory's name, which fails for ``hermes-qq-onebot``; collect it as a plain directory."""

    @pytest.hookimpl(tryfirst=True)
    def pytest_collect_directory(self, path, parent):
        if Path(path).resolve() == PLUGIN_ROOT:
            return pytest.Dir.from_parent(parent, path=path)
        return None


def pytest_configure(config):
    # Registered as a plugin, not a conftest hook: conftest hooks never see their parent directory.
    config.pluginmanager.register(_CollectPluginRootAsDirectory(), "hermes-qq-onebot-root")


from hermes_qq_onebot import adapter as adapter_module  # noqa: E402
from hermes_qq_onebot import config as config_module  # noqa: E402
from hermes_qq_onebot import main as main_module  # noqa: E402
from hermes_qq_onebot import message as message_module  # noqa: E402
from hermes_qq_onebot import ws as ws_module  # noqa: E402
from hermes_qq_onebot.utils import logger as plugin_logger  # noqa: E402

_PROXY_VARS = {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.upper().startswith("NAPCAT_") or key.lower() in _PROXY_VARS:
            monkeypatch.delenv(key)
    monkeypatch.setenv("NAPCAT_NO_PRINT", "1")
    # A bare no_proxy also stops urllib from falling back to the Windows registry proxy.
    monkeypatch.setenv("NO_PROXY", "*")
    home = tmp_path / "hermes_home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    temp_root = tmp_path / "tmp"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    # The adapter runs a setup prompt when stdin is a terminal and no QQ is allowed.
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    # Adapters publish their WS and config to message.py; every test starts without them.
    monkeypatch.setattr(message_module, "_ws", None, raising=False)
    monkeypatch.setattr(message_module, "_cfg", None, raising=False)
    monkeypatch.setattr(adapter_module, "适配器实例", None)
    # Jitter between OneBot calls only slows the tests down; the heartbeat refresh keeps its floor.
    monkeypatch.setattr(main_module, "random", SimpleNamespace(randint=lambda low, high: 0))
    monkeypatch.setattr(ws_module, "random", SimpleNamespace(randint=lambda low, high: low))
    level = plugin_logger.level
    yield
    plugin_logger.setLevel(level)
    for key in list(os.environ):
        if key.upper().startswith("NAPCAT_"):
            del os.environ[key]  # set by the code under test; monkeypatch restores the caller's own


@pytest.fixture(autouse=True)
def plugin_dir(tmp_path, monkeypatch) -> Path:
    """Where Config looks for ``config.yaml``; never the real plugin directory."""
    directory = tmp_path / "plugin"
    directory.mkdir()
    monkeypatch.setattr(config_module, "__file__", str(directory / "config.py"))
    return directory


@pytest.fixture(autouse=True)
def runtime_states(monkeypatch) -> list[str]:
    """Platform states the adapter publishes to Hermes, in order; nothing is written to disk."""
    from gateway import status
    states: list[str] = []

    def publish(**fields):
        if fields.get("platform") == "napcat":
            states.append(fields.get("platform_state"))
        return 0

    monkeypatch.setattr(status, "publish_runtime_status", publish)
    return states


@pytest.fixture
def download_dir(_isolate) -> Path:
    return Path(tempfile.gettempdir()) / "ntmp"


class RecordingContext:
    """The slice of Hermes' PluginContext that ``register()`` uses."""

    def __init__(self, registry):
        self.registry = registry
        self.platform: dict = {}
        self.tools: list[dict] = []

    def register_platform(self, **kwargs):
        from gateway.platform_registry import PlatformEntry
        self.platform = kwargs
        self.registry.register(PlatformEntry(**kwargs))

    def register_tool(self, **kwargs):
        self.tools.append(kwargs)


@pytest.fixture
def napcat_platform(monkeypatch) -> RecordingContext:
    """Register the plugin into a private platform registry so ``Platform("NapCat")`` resolves."""
    from gateway import platform_registry
    registry = platform_registry.PlatformRegistry()
    monkeypatch.setattr(platform_registry, "platform_registry", registry)
    ctx = RecordingContext(registry)
    adapter_module.register(ctx)
    return ctx


@pytest.fixture
def make_adapter(napcat_platform):
    """Build a NapCat适配器 from ``extra`` settings; by default USER and GROUP are allowed.

    Config only accepts ports 1-65535, so the WS server is pointed at port 0 afterwards: connecting binds a free
    port instead of the default one, which a real Hermes on this machine may be using.
    """
    from gateway.config import PlatformConfig

    def factory(**extra):
        settings = {"allowed_qqs": USER, "allowed_groups": GROUP}
        settings.update(extra)
        adapter = main_module.NapCat适配器(PlatformConfig(enabled=True, extra=settings))
        adapter.ws.端口 = 0
        return adapter

    return factory


@dataclass
class OneBotLink:
    ws: ws_module.WS
    events: list[dict]
    napcat: FakeNapCat | None = None


@pytest.fixture
async def ws_server():
    """Start the plugin's reverse-WS server on a free port; non-API frames land in ``events``."""
    servers: list[ws_module.WS] = []

    async def start(token: str = "", handler=None) -> OneBotLink:
        events: list[dict] = []

        async def record(data):
            events.append(data)

        server = ws_module.WS(handler or record, "127.0.0.1", 0, token)
        servers.append(server)
        await server.启动()
        return OneBotLink(server, events)

    yield start
    for server in servers:
        await server.停止()


@pytest.fixture
async def napcat_client():
    """Build FakeNapCat clients for a plugin WS server; all are closed at teardown."""
    clients: list[FakeNapCat] = []

    def build(ws, handlers=None, token: str = "") -> FakeNapCat:
        client = FakeNapCat(server_port(ws), handlers, token=token)
        clients.append(client)
        return client

    yield build
    for client in clients:
        await client.close()


@pytest.fixture
def onebot(ws_server, napcat_client):
    """A WS server with a logged-in FakeNapCat attached."""

    async def connect(handlers=None) -> OneBotLink:
        link = await ws_server()
        link.napcat = napcat_client(link.ws, handlers)
        await link.napcat.start()
        await async_wait_until(lambda: link.ws.bot_id is not None)
        return link

    return connect


@dataclass
class Harness:
    adapter: main_module.NapCat适配器
    napcat: FakeNapCat
    dispatched: list = field(default_factory=list)

    async def inbound(self, event: dict) -> list:
        """Feed one OneBot event to the adapter; return what it handed to the gateway."""
        before = len(self.dispatched)
        await self.adapter.处理WS事件(event)
        return self.dispatched[before:]


@pytest.fixture
async def napcat_adapter(make_adapter):
    """Start an adapter, connect a logged-in FakeNapCat and record gateway hand-offs."""
    harnesses: list[Harness] = []

    async def start(handlers=None, **extra) -> Harness:
        adapter = make_adapter(**extra)
        harness = Harness(adapter, FakeNapCat(0, handlers, token=adapter.cfg.ws_token))
        harnesses.append(harness)

        async def record(event):
            harness.dispatched.append(event)

        adapter.handle_message = record
        await adapter.connect()
        harness.napcat.port = server_port(adapter.ws)
        await harness.napcat.start()
        await async_wait_until(lambda: adapter.ws.bot_id is not None)
        return harness

    yield start
    for harness in harnesses:
        await harness.adapter.disconnect()
        await harness.napcat.close()

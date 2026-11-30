"""What the plugin registers with Hermes, and the first-run prompt for the allowlists."""
import io
import sys
from types import SimpleNamespace

import pytest

from hermes_constants import get_env_path
from hermes_qq_onebot import main as main_module
from onebot_fakes import USER


def test_registers_the_napcat_platform(napcat_platform):
    entry = napcat_platform.platform
    assert (entry["name"], entry["allowed_users_env"], entry["allow_all_env"]) == (
        "napcat", "NAPCAT_ALLOWED_QQS", "NAPCAT_ALLOW_ALL_QQS")
    assert entry["check_fn"]() is True


def test_registers_its_tools_in_the_napcat_toolset(napcat_platform):
    tools = {tool["name"]: tool for tool in napcat_platform.tools}
    assert set(tools) == {"send_onebot_message", "call_onebot_action"}
    for name, tool in tools.items():
        assert (tool["toolset"], tool["is_async"], tool["schema"]["name"]) == ("napcat", True, name)


def test_tools_are_offered_once_an_adapter_exists(napcat_platform):
    from gateway.config import PlatformConfig
    [check] = {tool["check_fn"] for tool in napcat_platform.tools}
    assert check() is False
    napcat_platform.platform["adapter_factory"](PlatformConfig(enabled=True, extra={"allowed_qqs": USER, "ws_port": 0}))
    assert check() is True


def test_invalid_config_fails_adapter_creation(make_adapter):
    with pytest.raises(RuntimeError, match="NapCat适配器初始化失败"):
        make_adapter(ws_port="not-a-port")


class Terminal(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def answers(monkeypatch):
    """Make stdin a terminal and answer the adapter's prompts in order."""
    queue: list[str] = []

    def answer(prompt=""):
        assert queue, f"unexpected prompt: {prompt}"
        return queue.pop(0)

    monkeypatch.setattr(sys, "stdin", Terminal())
    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(main_module, "time", SimpleNamespace(sleep=lambda seconds: None))
    yield queue
    assert queue == [], "prompts not shown"


def test_no_prompt_without_a_terminal(make_adapter, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": pytest.fail(f"prompted: {prompt}"))
    assert make_adapter(allowed_qqs="", allowed_groups="").cfg.允许的用户 == []
    assert not get_env_path().exists()


def test_first_run_prompt_saves_the_allowed_qqs(make_adapter, answers):
    env = get_env_path()
    env.write_text("# 旧值：NAPCAT_ALLOWED_QQS=1\nNAPCAT_ALLOWED_QQS=1\nOTHER_KEY=x\n", encoding="utf-8")
    answers += ["12a", "111，222", "y", "n"]
    adapter = make_adapter(allowed_qqs="", allowed_groups="")
    assert adapter.cfg.允许的用户 == ["111", "222"]
    lines = env.read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if line.startswith("NAPCAT_ALLOWED_QQS=")] == ["NAPCAT_ALLOWED_QQS=111，222"]
    assert "# 旧值：NAPCAT_ALLOWED_QQS=1" in lines and "OTHER_KEY=x" in lines


def test_first_run_prompt_can_save_the_allowed_groups(make_adapter, answers):
    answers += ["111", "y", "y", "500, 600", "y"]
    adapter = make_adapter(allowed_qqs="", allowed_groups="")
    assert (adapter.cfg.允许的用户, adapter.cfg.允许的群) == (["111"], ["500", "600"])
    lines = get_env_path().read_text(encoding="utf-8").splitlines()
    assert "NAPCAT_ALLOWED_QQS=111" in lines and "NAPCAT_ALLOWED_GROUPS=500, 600" in lines


def test_first_run_prompt_can_be_skipped(make_adapter, answers):
    answers += ["q", "n"]
    assert make_adapter(allowed_qqs="", allowed_groups="").cfg.允许的用户 == []
    assert not get_env_path().exists()

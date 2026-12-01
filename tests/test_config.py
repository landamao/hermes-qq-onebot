"""Config: where settings come from and how each one is parsed."""
import logging

import pytest

from hermes_qq_onebot.config import Config
from hermes_qq_onebot.utils import logger

MB = 1024 * 1024


def test_defaults():
    cfg = Config({})
    assert (cfg.ws_host, cfg.ws_port, cfg.ws_token) == ("127.0.0.1", 16700, "")
    assert cfg.下载限制 == {"图片": 10 * MB, "语音": 10 * MB, "视频": 10 * MB, "文件": 10 * MB}
    assert cfg.正则编译列表 == []
    assert (cfg.匹配后删除, cfg.艾特触发, cfg.私聊总是触发, cfg.自动发送本地文件) == (True, True, False, False)
    assert (cfg.允许的用户, cfg.允许所有用户, cfg.允许的群, cfg.允许所有群) == ([], False, [], False)
    assert (cfg.贴表情列表, cfg.合并转发阈值, cfg.指令前缀, cfg.日志级别) == ([], 800, "/", "info")


def test_environment_overrides_platform_extra(monkeypatch):
    monkeypatch.setenv("NAPCAT_WS_PORT", "6800")
    monkeypatch.setenv("NAPCAT_COMMAND_PREFIX", "#")
    cfg = Config({"ws_port": 6700, "command_prefix": "!", "ws_host": "0.0.0.0"})
    assert (cfg.ws_port, cfg.指令前缀, cfg.ws_host) == (6800, "#", "0.0.0.0")


def test_plugin_config_yaml_replaces_platform_extra(plugin_dir):
    (plugin_dir / "config.yaml").write_text("ws_port: 7000\nallowed_qqs: '111'\n", encoding="utf-8")
    cfg = Config({"ws_port": 6700, "ws_host": "0.0.0.0", "allowed_groups": "500"})
    assert (cfg.ws_port, cfg.允许的用户) == (7000, ["111"])
    # Nothing from extra is merged in.
    assert (cfg.ws_host, cfg.允许的群) == ("127.0.0.1", [])


def test_environment_overrides_plugin_config_yaml(plugin_dir, monkeypatch):
    (plugin_dir / "config.yaml").write_text("ws_port: 7000\n", encoding="utf-8")
    monkeypatch.setenv("NAPCAT_WS_PORT", "7100")
    assert Config({}).ws_port == 7100


def test_empty_plugin_config_yaml_means_defaults(plugin_dir):
    (plugin_dir / "config.yaml").write_text("# 全部用默认值\n", encoding="utf-8")
    assert Config({"ws_port": 6700}).ws_port == 16700


def test_plugin_config_yaml_must_be_a_mapping(plugin_dir):
    (plugin_dir / "config.yaml").write_text("- ws_port\n- 7000\n", encoding="utf-8")
    with pytest.raises(ValueError):
        Config({})


def test_ws_settings_are_trimmed(monkeypatch):
    monkeypatch.setenv("NAPCAT_WS_TOKEN", "  s3cret ")
    cfg = Config({"ws_host": " 0.0.0.0 ", "ws_port": "6701"})
    assert (cfg.ws_host, cfg.ws_port, cfg.ws_token) == ("0.0.0.0", 6701, "s3cret")


@pytest.mark.parametrize("port", [1, 65535])
def test_ws_port_range_is_inclusive(port):
    assert Config({"ws_port": port}).ws_port == port


@pytest.mark.parametrize("port", [0, 65536, -1])
def test_ws_port_outside_the_range_is_rejected(port):
    with pytest.raises(ValueError, match="1~65535"):
        Config({"ws_port": port})


@pytest.mark.parametrize("value, expected", [
    ("512KB", 512 * 1024), ("512k", 512 * 1024), ("20MB", 20 * MB), ("1.5m", 1.5 * MB),
    ("2GB", 2 * 1024 * MB), ("2048B", 2048), ("5", 5 * MB), (30, 30 * MB),
    ("0", float("inf")), (-1, float("inf")),
    ("lots", 10 * MB),
])
def test_download_limit_units(value, expected):
    assert Config({"download_limits": {"file": value}}).下载限制["文件"] == expected


def test_download_limit_per_kind():
    cfg = Config({"download_limits": {"image": "1MB", "record": "2MB", "video": "3MB", "file": "4MB"}})
    assert cfg.下载限制 == {"图片": 1 * MB, "语音": 2 * MB, "视频": 3 * MB, "文件": 4 * MB}


def test_mention_patterns_from_a_list():
    cfg = Config({"mention_patterns": ["^纳西妲", "  ", 3, " 。。$ ", "("]})
    # Blank and non-string entries are dropped, an invalid regex is skipped when compiling.
    assert [p.pattern for p in cfg.正则编译列表] == ["^纳西妲", "。。$"]


def test_mention_pattern_from_the_environment_is_a_single_pattern(monkeypatch):
    monkeypatch.setenv("NAPCAT_MENTION_PATTERNS", " ^小助手, ")
    assert [p.pattern for p in Config({}).正则编译列表] == ["^小助手,"]


def test_mention_patterns_of_the_wrong_type_are_rejected():
    with pytest.raises(ValueError):
        Config({"mention_patterns": {"^纳西妲": True}})


@pytest.mark.parametrize("raw, expected", [
    ("yes", True), ("TRUE", True), ("on", True), ("1", True), ("Y", True),
    ("no", False), ("0", False), ("off", False), ("", False),
])
def test_boolean_from_the_environment(monkeypatch, raw, expected):
    monkeypatch.setenv("NAPCAT_PRIVATE_ALWAYS_WAKE", raw)
    assert Config({}).私聊总是触发 is expected


@pytest.mark.parametrize("raw, expected", [(True, True), (False, False), (1, True), (0, False), (None, True)])
def test_boolean_from_config(raw, expected):
    assert Config({"at_self_wake": raw}).艾特触发 is expected


@pytest.mark.parametrize("raw", ["111,222", "111，222", " 111 , 222 ", ["111", "222"], ["111,222"], [111, 222]])
def test_allowed_qqs_formats(raw):
    assert Config({"allowed_qqs": raw}).允许的用户 == ["111", "222"]


def test_non_numeric_allowlist_entries_are_dropped():
    cfg = Config({"allowed_qqs": "111,abc,222", "allowed_groups": "500,群,600"})
    assert (cfg.允许的用户, cfg.允许的群) == (["111", "222"], ["500", "600"])


def test_star_allows_every_user():
    cfg = Config({"allowed_qqs": "111,*"})
    assert (cfg.允许的用户, cfg.允许所有用户) == (["*"], True)
    assert cfg.通过该用户("999", None)


def test_allow_all_switch_turned_off_disables_star(monkeypatch):
    monkeypatch.setenv("NAPCAT_ALLOW_ALL_QQS", "0")
    cfg = Config({"allowed_qqs": "*"})
    assert not cfg.允许所有用户
    assert not cfg.通过该用户("999", None)


def test_star_allows_every_group_but_still_checks_the_user():
    cfg = Config({"allowed_qqs": "111", "allowed_groups": "*"})
    assert cfg.允许所有群
    assert cfg.通过该用户("111", "777")
    assert not cfg.通过该用户("222", "777")


@pytest.mark.parametrize("uid, gid, allowed", [
    ("111", None, True), ("111", "", True), ("222", None, False),
    ("111", "500", True), ("111", "600", False), ("222", "500", False),
])
def test_user_and_group_allowlists(uid, gid, allowed):
    cfg = Config({"allowed_qqs": "111", "allowed_groups": "500"})
    assert cfg.通过该用户(uid, gid) is allowed


def test_reaction_emoji_is_picked_from_the_list():
    cfg = Config({"emoji_ids": "66, 76，124"})
    assert cfg.贴表情列表 == ["66", "76", "124"]
    assert {cfg.随机表情() for _ in range(50)} <= {"66", "76", "124"}


@pytest.mark.parametrize("raw, expected", [("1200", 1200), ("800.0", 800), (500.7, 500)])
def test_merge_forward_threshold(raw, expected):
    assert Config({"merge_forward_threshold": raw}).合并转发阈值 == expected


def test_blank_command_prefix_falls_back_to_slash():
    assert Config({"command_prefix": "  "}).指令前缀 == "/"


def test_log_level_applies_to_the_plugin_logger():
    Config({"log_level": "DEBUG"})
    assert logger.level == logging.DEBUG
    Config({"log_level": "nonsense"})
    assert logger.level == logging.INFO

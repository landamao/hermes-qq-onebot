"""utils: the LRU cache, regex compiling, console output and file downloads."""
import asyncio
import contextlib
import gzip
import logging
import re
from pathlib import Path

import pytest

from hermes_qq_onebot.utils import ColorFormatter, 下载文件, 打印, 简易LRU缓存, 编译正则


def test_lru_cache_evicts_the_least_recently_used_entry():
    cache = 简易LRU缓存(最大容量=2)
    cache["a"] = 1
    cache["b"] = 2
    assert cache.get("a") == 1
    cache["c"] = 3
    assert "b" not in cache
    assert cache["a"] == 1
    cache["d"] = 4
    assert ("c" in cache, "a" in cache, "d" in cache, len(cache)) == (False, True, True, 2)


def test_lru_cache_overwrite_refreshes_the_entry():
    cache = 简易LRU缓存(最大容量=2)
    cache["a"] = 1
    cache["b"] = 2
    cache["a"] = 10
    cache["c"] = 3
    assert (cache.get("a"), "b" in cache) == (10, False)


def test_lru_cache_default_pop_and_clear():
    cache = 简易LRU缓存()
    assert cache.get("missing", "fallback") == "fallback"
    cache["k"] = "v"
    assert cache.pop("k") == "v" and "k" not in cache
    cache["k"] = "v"
    cache.clear()
    assert len(cache) == 0


def test_compile_patterns_skips_invalid_and_empty_entries():
    precompiled = re.compile("x+")
    assert [p.pattern for p in 编译正则(["^a", "", "(", precompiled, None])] == ["^a", "x+"]


def test_console_print_is_silenced_by_napcat_no_print(capsys, monkeypatch):
    打印("已连接")
    assert capsys.readouterr().out == ""
    monkeypatch.setenv("NAPCAT_NO_PRINT", "0")
    打印("已连接")
    assert "已连接" in capsys.readouterr().out


def test_color_formatter_does_not_alter_the_shared_record():
    record = logging.LogRecord("NapCat", logging.ERROR, __file__, 1, "boom", None, None)
    assert "ERRO boom" in ColorFormatter("%(levelname)s %(message)s").format(record)
    # Other handlers format the same record afterwards.
    assert record.levelname == "ERROR"


async def test_download_copies_a_file_url(tmp_path, download_dir):
    source = tmp_path / "source.txt"
    source.write_bytes(b"hello")
    path = Path(await 下载文件(source.as_uri(), "copy.txt"))
    assert path == download_dir / "copy.txt"
    assert path.read_bytes() == b"hello"


async def test_download_keeps_only_the_base_name(tmp_path, download_dir):
    source = tmp_path / "source.txt"
    source.write_bytes(b"x")
    assert Path(await 下载文件(source.as_uri(), "../../escape.txt")) == download_dir / "escape.txt"


@pytest.mark.parametrize("name", [None, "", "  "])
async def test_download_without_a_name_takes_it_from_the_url(tmp_path, download_dir, name):
    source = tmp_path / "pic.png"
    source.write_bytes(b"x")
    assert Path(await 下载文件(source.as_uri(), name)) == download_dir / "pic.png"


@pytest.mark.parametrize("name, saved_as", [
    ("a<b>c.txt", "a_b_c.txt"),
    ("年度报告2026.pdf", "年度报告20.pdf"),
    ("CON.txt", "_CON.txt"),
    # Cutting the stem to six characters must not leave a trailing space or a bare device name.
    ("hello world", "hello"),
    ("NUL   x", "_NUL"),
])
async def test_download_saves_under_a_cleaned_short_name(tmp_path, download_dir, name, saved_as):
    source = tmp_path / "source.txt"
    source.write_bytes(b"x")
    path = Path(await 下载文件(source.as_uri(), name))
    assert (path, path.read_bytes()) == (download_dir / saved_as, b"x")


async def test_download_does_not_overwrite_an_existing_file(tmp_path, download_dir):
    source = tmp_path / "source.txt"
    source.write_bytes(b"new")
    download_dir.mkdir(parents=True)
    (download_dir / "same.txt").write_bytes(b"old")
    path = Path(await 下载文件(source.as_uri(), "same.txt"))
    assert (path.parent, path.suffix, path.read_bytes()) == (download_dir, ".txt", b"new")
    assert (download_dir / "same.txt").read_bytes() == b"old"


async def test_download_of_a_missing_local_file_fails(tmp_path, download_dir):
    assert await 下载文件((tmp_path / "missing.txt").as_uri(), "missing.txt") is None
    assert list(download_dir.iterdir()) == []


@pytest.mark.parametrize("url, name", [
    ("", "a.txt"),
    ("ftp://example.invalid/a.txt", "a.txt"),
    ("data:text/plain,hi", "a.txt"),
])
async def test_download_rejects_unusable_input(url, name):
    assert await 下载文件(url, name) is None


@contextlib.asynccontextmanager
async def http_server(status: int, body: bytes, headers: str = ""):
    """A one-route HTTP/1.1 server on localhost answering every request with ``status`` and ``body``;
    ``headers`` holds extra ``Name: value\\r\\n`` lines."""

    async def respond(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        head = f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n{headers}Connection: close\r\n\r\n"
        writer.write(head.encode() + body)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    finally:
        server.close()
        await server.wait_closed()


async def test_download_over_http(download_dir):
    async with http_server(200, b"\x89PNG data") as base:
        path = Path(await 下载文件(f"{base}/files/pic.png", "pic.png"))
    assert (path, path.read_bytes()) == (download_dir / "pic.png", b"\x89PNG data")


async def test_download_of_a_gzip_encoded_response_is_complete(download_dir):
    # Content-Length counts the compressed bytes on the wire; the saved file holds the decoded ones.
    content = b"hello " * 1000
    async with http_server(200, gzip.compress(content), "Content-Encoding: gzip\r\n") as base:
        path = await 下载文件(f"{base}/files/notes.txt", "notes.txt")
    assert path is not None and Path(path).read_bytes() == content


async def test_failed_http_download_leaves_nothing_behind(download_dir):
    async with http_server(404, b"not found") as base:
        assert await 下载文件(f"{base}/files/pic.png", "pic.png") is None
    assert list(download_dir.iterdir()) == []

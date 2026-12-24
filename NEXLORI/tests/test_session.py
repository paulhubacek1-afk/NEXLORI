import json

from nexlori.core.session import MAX_TABS, is_restorable, save_session, take_session


def test_only_web_and_known_internal_pages_are_restorable():
    assert is_restorable("https://example.com/a?b=1") and is_restorable("nexlori://game")
    for url in ("", None, "about:blank", "file:///etc/passwd", "javascript:alert(1)", "nexlori://settings",
                "https://", "http://[", "https://a.example/" + "x" * 5000):
        assert not is_restorable(url)


def test_session_round_trip_is_single_use_and_keeps_the_active_tab(tmp_path):
    path = tmp_path / "session.json"
    tabs = [{"url": "about:blank", "title": ""}, {"url": "https://a.example/", "title": "Ä"},
            {"url": "https://b.example/", "title": "B"}]
    assert save_session(path, tabs, active=2)
    session = take_session(path)
    assert [t["url"] for t in session["tabs"]] == ["https://a.example/", "https://b.example/"]
    assert session["tabs"][0]["title"] == "Ä" and session["active"] == 1
    assert take_session(path) is None and not path.exists()


def test_empty_session_removes_an_old_file_and_large_ones_are_capped(tmp_path):
    path = tmp_path / "session.json"
    save_session(path, [{"url": f"https://e.example/{i}", "title": ""} for i in range(200)], active=199)
    assert len(json.loads(path.read_text(encoding="utf-8"))["tabs"]) == MAX_TABS
    assert not save_session(path, [{"url": "about:blank"}], active=0)
    assert not path.exists()


def test_broken_session_files_are_ignored_and_removed(tmp_path):
    path = tmp_path / "session.json"
    for content in ("{", "[]", '{"tabs": 5}', '{"tabs": [1, {"url": "file:///x"}]}'):
        path.write_text(content, encoding="utf-8")
        assert take_session(path) is None and not path.exists()
    path.write_text('{"tabs": [{"url": "https://a.example/"}], "active": 99}', encoding="utf-8")
    assert take_session(path)["active"] == 0

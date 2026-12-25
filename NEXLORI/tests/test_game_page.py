from nexlori.core.arcade import MAX_SCORE, MESSAGE_PREFIX, load_scores, record_score
from nexlori.core.themes import BUILTIN_THEMES, contrast_ratio
from nexlori.game_page import game_page_html, snake_colors


def test_game_page_is_self_contained_and_uses_the_theme():
    for theme in BUILTIN_THEMES.values():
        html = game_page_html(theme, {"turbo": 70})
        assert '<html lang="de">' in html and 'id="board"' in html and 'id="start"' in html and 'id="pause"' in html
        assert "https://" not in html and "http://" not in html
        assert "@CONFIG@" not in html and "@ACCENT@" not in html and theme.accent in html
        assert '"turbo": 70' in html
        assert all(contrast_ratio(color, theme.surface) >= 2.2 for color in snake_colors(theme))


def test_game_respects_the_animation_setting():
    assert '"motion": false' in game_page_html(motion="off") and "animation:none!important" in game_page_html(motion="off")
    assert '"motion": true' in game_page_html(motion="reduced")


def test_scores_only_accept_valid_higher_values(tmp_path):
    path = tmp_path / "arcade.json"
    assert load_scores(path) == {}
    assert record_score(path, MESSAGE_PREFIX + '{"mode":"classic","score":120}')
    assert not record_score(path, MESSAGE_PREFIX + '{"mode":"classic","score":90}')
    for bad in ('{"mode":"x","score":5}', '{"mode":"classic","score":"9999"}', '{"mode":"classic","score":true}',
                '{"mode":["classic"],"score":5}', "[]", "{", '{"mode":"classic","score":%d}' % (MAX_SCORE + 1)):
        assert not record_score(path, MESSAGE_PREFIX + bad)
    assert not record_score(path, '{"mode":"classic","score":500}')
    assert load_scores(path) == {"classic": 120}
    path.write_text('{"classic": -4, "turbo": 30, "evil": 1}', encoding="utf-8")
    assert load_scores(path) == {"turbo": 30}

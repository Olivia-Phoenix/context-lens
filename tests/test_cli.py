import pytest

from context_lens.cli import build_parser, make_url, resolve_default_session


class Sessions:
    def list_sessions(self, limit=20):
        return [
            {
                "id": "ses_recent",
                "title": "r",
                "location": {"directory": "D:\\other"},
                "time": {"updated": 30},
            },
            {
                "id": "ses_local",
                "title": "l",
                "location": {"directory": "D:\\work"},
                "time": {"updated": 10},
            },
        ]


def test_resolve_default_session_precedence():
    assert (
        resolve_default_session(
            Sessions(), "ses_explicit", {"OPENCODE_SESSION_ID": "ses_env"}, "D:\\work"
        )
        == "ses_explicit"
    )
    assert (
        resolve_default_session(
            Sessions(), None, {"OPENCODE_SESSION_ID": "ses_env"}, "D:\\work"
        )
        == "ses_env"
    )
    assert resolve_default_session(Sessions(), None, {}, "D:\\work") == "ses_local"
    assert resolve_default_session(Sessions(), None, {}, "D:\\nowhere") == "ses_recent"
    with pytest.raises(ValueError):
        resolve_default_session(Sessions(), "bad id", {}, "D:\\work")


def test_parser_defaults_and_url():
    args = build_parser().parse_args([])
    assert (args.session, args.port, args.no_open, args.opencode) == (
        None,
        0,
        False,
        "opencode",
    )
    assert make_url(8765, "ses_a") == "http://127.0.0.1:8765/?session=ses_a"
    assert make_url(8765, None) == "http://127.0.0.1:8765/"

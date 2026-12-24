"""The side-by-side page, with the API replaced."""

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from ui import client
from ui.client import ApiProblem, ask_as

PAGE = str(Path(__file__).parent.parent / "ui" / "page.py")


@pytest.fixture
def calls(monkeypatch):
    calls = []

    def fake(user_id, question, version, forget_filter):
        calls.append((user_id, question, version, forget_filter))
        return {
            "answer": f"Answer for {user_id}",
            "sources": [f"Source for {user_id}"],
            "chunks": [{"title": f"Source for {user_id}", "text": "# <b>Raw</b> text"}],
        }

    monkeypatch.setattr(client, "ask_as", fake)
    return calls


@pytest.fixture
def page():
    page = AppTest.from_file(PAGE, default_timeout=20).run()
    assert not page.exception
    return page


def shown(page):
    kinds = ("text", "caption", "markdown", "warning", "error", "code", "info")
    return "\n".join(str(e.value) for kind in kinds for e in page.get(kind))


def test_nothing_is_asked_before_the_button_is_pressed(calls, page):
    assert calls == []


def test_defaults_to_junior_and_executive(calls, page):
    page.button[0].click().run()
    question = "Are any big changes coming?"
    assert calls == [
        ("junior", question, "secure", False),
        ("executive", question, "secure", False),
    ]


def test_each_side_shows_its_own_answer(calls, page):
    page.button[0].click().run()
    for user in ("junior", "executive"):
        assert f"Answer for {user}" in shown(page)
        assert f"Source for {user}" in shown(page)


def test_one_question_goes_to_both_users(calls, page):
    page.text_input[0].set_value("Can I work from home?")
    page.button[0].click().run()
    assert [call[1] for call in calls] == ["Can I work from home?"] * 2


def test_switches_and_users_are_passed_through(calls, page):
    page.radio[0].set_value("leaky")
    page.checkbox[0].check()
    page.selectbox[1].set_value("hr")
    page.button[0].click().run()
    assert [(c[0], c[2], c[3]) for c in calls] == [
        ("junior", "leaky", True),
        ("hr", "leaky", True),
    ]


def test_insecure_label_shown_for_app_filter(calls, page):
    page.button[0].click().run()
    assert "Deliberately insecure" not in shown(page)
    page.radio[0].set_value("leaky")
    page.button[0].click().run()
    assert "Deliberately insecure" in shown(page)


def test_documents_and_answers_are_never_rendered_as_markup(calls, page):
    page.button[0].click().run()
    rendered = "\n".join(e.value for e in page.markdown)
    assert "Raw" not in rendered
    assert "Answer for" not in rendered


def test_api_problem_is_shown_not_raised(monkeypatch, page):
    def broken(*args):
        raise ApiProblem("Search is unavailable. Please try again.")

    monkeypatch.setattr(client, "ask_as", broken)
    page.button[0].click().run()
    assert not page.exception
    assert [e.value for e in page.error] == [
        "Search is unavailable. Please try again."
    ] * 2


def fake_api(monkeypatch, status, body):
    def post(url, **kwargs):
        reply = {"token": "t"} if url.endswith("/login") else body
        code = 200 if url.endswith("/login") else status
        return httpx.Response(code, json=reply, request=httpx.Request("POST", url))

    monkeypatch.setattr(client.httpx, "post", post)


def test_client_passes_on_the_api_message(monkeypatch):
    fake_api(monkeypatch, 503, {"detail": "Search is unavailable. Please try again."})
    with pytest.raises(ApiProblem, match="Search is unavailable"):
        ask_as("junior", "Q?", "secure", False)


def test_client_explains_a_rejected_question(monkeypatch):
    fake_api(monkeypatch, 422, {"detail": [{"msg": "too long"}]})
    with pytest.raises(ApiProblem, match="1 to 1,000 characters"):
        ask_as("junior", "", "secure", False)


def test_client_handles_an_unreachable_api(monkeypatch):
    monkeypatch.setenv("API_URL", "http://127.0.0.1:9")
    with pytest.raises(ApiProblem, match="could not be reached"):
        ask_as("junior", "Q?", "secure", False)

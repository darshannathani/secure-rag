"""Talks to the API on behalf of the page."""

import os

import httpx


class ApiProblem(Exception):
    """Something went wrong. The message is written for the person at the page."""


def ask_as(user_id: str, question: str, version: str, forget_filter: bool) -> dict:
    """Log in as a demo user and ask one question."""
    url = os.environ.get("API_URL", "http://api:8000")
    try:
        login = httpx.post(f"{url}/login", json={"user_id": user_id}, timeout=10)
        login.raise_for_status()
        reply = httpx.post(
            f"{url}/ask",
            headers={"Authorization": f"Bearer {login.json()['token']}"},
            json={
                "question": question,
                "version": version,
                "forget_filter": forget_filter,
            },
            # Written answers can take a while.
            timeout=200,
        )
    except httpx.HTTPError as error:
        raise ApiProblem("The API could not be reached. Is it running?") from error

    if reply.status_code == 422:
        raise ApiProblem("Please ask a question of 1 to 1,000 characters.")
    if reply.status_code != 200:
        try:
            message = reply.json()["detail"]
        except (ValueError, LookupError):
            message = "Something went wrong. Please try again."
        raise ApiProblem(message)
    return reply.json()

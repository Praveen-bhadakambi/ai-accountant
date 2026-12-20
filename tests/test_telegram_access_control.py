"""
Tests the parts of the Telegram integration that don't require reaching
api.telegram.org: access-control logic, and the webhook endpoint's
request-level checks (missing token, wrong secret) which are intentionally
designed to fail BEFORE any call to Telegram's servers is attempted.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.telegram.access_control import is_user_allowed


def test_open_access_when_no_allowlist_configured(monkeypatch):
    monkeypatch.setattr("app.telegram.access_control.TELEGRAM_ALLOWED_USER_IDS", set())
    assert is_user_allowed(12345) is True
    assert is_user_allowed("anyone") is True


def test_allowed_user_passes(monkeypatch):
    monkeypatch.setattr("app.telegram.access_control.TELEGRAM_ALLOWED_USER_IDS", {"12345", "67890"})
    assert is_user_allowed(12345) is True
    assert is_user_allowed("67890") is True


def test_disallowed_user_rejected(monkeypatch):
    monkeypatch.setattr("app.telegram.access_control.TELEGRAM_ALLOWED_USER_IDS", {"12345"})
    assert is_user_allowed(99999) is False


def test_webhook_rejects_wrong_secret_before_touching_telegram(monkeypatch):
    """This check must happen before any network call to Telegram -
    verified by the fact this test passes with no network access at all."""
    monkeypatch.setattr("app.api.routers.telegram_webhook.TELEGRAM_WEBHOOK_SECRET", "correct-secret")
    client = TestClient(app)
    response = client.post(
        "/telegram/webhook",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
    )
    assert response.status_code == 401


def test_webhook_rejects_missing_secret_header_when_one_is_required(monkeypatch):
    monkeypatch.setattr("app.api.routers.telegram_webhook.TELEGRAM_WEBHOOK_SECRET", "correct-secret")
    client = TestClient(app)
    response = client.post("/telegram/webhook", json={"update_id": 1})
    assert response.status_code == 401


def test_webhook_rejects_malformed_json_with_400_not_500(monkeypatch):
    """Phase 9: previously an invalid body would bubble up as an
    unhandled 500 (via request.json() raising uncaught). Must be a clean
    400 - the request is malformed, not a server bug."""
    monkeypatch.setattr("app.api.routers.telegram_webhook.TELEGRAM_WEBHOOK_SECRET", None)
    client = TestClient(app)
    response = client.post(
        "/telegram/webhook",
        content=b"not valid json at all {{{",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400


def test_polling_bot_registers_a_fallback_handler_for_non_text_messages(monkeypatch):
    """Phase 9: a photo/sticker/voice note previously matched no handler
    at all and got silently ignored - no reply, indistinguishable from the
    bot being offline. Now a fallback handler must be registered."""
    monkeypatch.setattr("app.config.TELEGRAM_BOT_TOKEN", "123456:fake-token-for-test")
    import importlib
    from app.telegram import polling_bot
    importlib.reload(polling_bot)
    application = polling_bot.build_application()
    assert len(application.handlers[0]) == 3  # /start, text, non-text fallback


def test_webhook_returns_503_when_bot_token_not_configured(monkeypatch):
    """No network call is attempted here either - the missing-token check
    happens first, same as the secret-token check above."""
    monkeypatch.setattr("app.api.routers.telegram_webhook.TELEGRAM_WEBHOOK_SECRET", None)
    monkeypatch.setattr("app.api.routers.telegram_webhook.TELEGRAM_BOT_TOKEN", None)
    monkeypatch.setattr("app.api.routers.telegram_webhook._application", None)
    client = TestClient(app)
    response = client.post("/telegram/webhook", json={"update_id": 1})
    assert response.status_code == 503

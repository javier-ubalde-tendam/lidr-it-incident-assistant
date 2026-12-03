import pytest
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest

from fake_api import (
    DISPLAY_NAME,
    PASSWORD,
    TOKEN,
    USERNAME,
    FakeApi,
    login,
    new_app,
    sidebar_text,
    ticket_record,
    visible_text,
)
from incident_ui.state import AuthSession

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-001", "002:FR-038", "002:FR-039")]


def submit(app: AppTest, username: str, password: str) -> AppTest:
    app.text_input(key="login_username").input(username)
    app.text_input(key="login_password").input(password)
    app.button(key="login_submit").click()
    return app.run()


def test_unauthenticated_visitors_only_see_the_login_form_and_no_data_is_requested() -> None:
    fake = FakeApi(records=[ticket_record(1)])

    app = new_app(fake).run()

    assert not app.exception
    assert app.text_input(key="login_username") is not None
    assert app.text_input(key="login_password").proto.type == TextInput.PASSWORD
    assert fake.requests == []
    assert "INC0001" not in visible_text(app)


def test_the_login_form_states_the_allowed_username_format() -> None:
    text = visible_text(new_app(FakeApi()).run())

    assert "3–64" in text
    assert "minúsculas" in text and "a-z" in text and "0-9" in text


def test_wrong_credentials_show_a_generic_error_and_keep_the_login_form() -> None:
    fake = FakeApi()

    app = submit(new_app(fake).run(), USERNAME, "otra-contrasena-12")

    assert [e.value for e in app.error] == ["Usuario o contraseña incorrectos."]
    assert app.text_input(key="login_username") is not None
    assert fake.calls("GET", "/tickets") == []


def test_successful_login_shows_the_visible_name_and_the_ticket_list() -> None:
    fake = FakeApi(records=[ticket_record(1)])

    app = login(new_app(fake))

    assert not app.exception
    assert DISPLAY_NAME in sidebar_text(app)
    assert "INC0001" in visible_text(app)
    assert len(fake.calls("POST", "/auth/login")) == 1


def test_the_token_lives_only_in_the_session_state() -> None:
    app = login(new_app(FakeApi(records=[ticket_record(1)])))

    session = app.session_state["auth_session"]
    assert isinstance(session, AuthSession) and session.token == TOKEN
    assert TOKEN not in visible_text(app) and PASSWORD not in visible_text(app)
    assert PASSWORD not in repr(session)


def test_a_reload_requires_identifying_again() -> None:
    fake = FakeApi(records=[ticket_record(1)])
    login(new_app(fake))

    reloaded = new_app(fake).run()

    assert reloaded.text_input(key="login_username") is not None
    assert DISPLAY_NAME not in sidebar_text(reloaded)


def test_logout_revokes_the_session_and_returns_to_the_login_form() -> None:
    fake = FakeApi(records=[ticket_record(1)])
    app = login(new_app(fake))

    app.sidebar.button(key="logout").click()
    app.run()

    assert len(fake.calls("POST", "/auth/logout")) == 1
    assert "auth_session" not in app.session_state
    assert app.text_input(key="login_username") is not None
    assert "INC0001" not in visible_text(app)


def test_logout_still_ends_the_local_session_if_the_api_is_unreachable() -> None:
    import httpx

    fake = FakeApi(records=[ticket_record(1)])
    app = login(new_app(fake))
    fake.outage = lambda request: (_ for _ in ()).throw(httpx.ConnectError("down"))

    app.sidebar.button(key="logout").click()
    app.run()

    assert "auth_session" not in app.session_state
    assert app.text_input(key="login_username") is not None


@pytest.mark.parametrize("username", ["Ana.Tecnica", "ab", "ana tecnica", "ana@corp", "x" * 65])
def test_invalid_usernames_are_rejected_explicitly_and_never_normalised(username: str) -> None:
    fake = FakeApi()

    app = submit(new_app(fake).run(), username, PASSWORD)

    assert fake.calls("POST", "/auth/login") == []
    assert "no cumple el formato" in app.error[0].value
    assert app.text_input(key="login_username").value == username


def test_an_empty_password_is_not_sent() -> None:
    fake = FakeApi()

    app = submit(new_app(fake).run(), USERNAME, "")

    assert fake.calls("POST", "/auth/login") == []
    assert "contraseña" in app.error[0].value


def test_an_unavailable_api_is_reported_comprehensibly_without_internal_details() -> None:
    import httpx

    fake = FakeApi()
    fake.outage = lambda request: (_ for _ in ()).throw(httpx.ConnectError("[Errno 111] refused"))

    app = submit(new_app(fake).run(), USERNAME, PASSWORD)

    assert app.error[0].value.startswith("No se puede contactar")
    assert "Errno" not in visible_text(app)


def test_a_401_during_navigation_returns_to_login_with_a_notice() -> None:
    fake = FakeApi(records=[ticket_record(1)])
    app = login(new_app(fake))

    fake.revoke_sessions()
    app.button(key="open_1").click()
    app.run()

    assert "auth_session" not in app.session_state
    assert app.text_input(key="login_username") is not None
    assert "sesión ha caducado" in visible_text(app)
    assert "INC0001" not in visible_text(app)


def test_a_session_past_its_expiry_is_dropped_before_any_request() -> None:
    from datetime import timedelta

    fake = FakeApi(records=[ticket_record(1)], expires_in=timedelta(seconds=-5))

    app = login(new_app(fake))

    assert fake.calls("GET", "/tickets") == []
    assert app.text_input(key="login_username") is not None
    assert "sesión ha caducado" in visible_text(app)


def test_state_of_a_previous_session_is_not_inherited_after_logout() -> None:
    fake = FakeApi(records=[ticket_record(1)])
    app = login(new_app(fake))
    app.button(key="open_1").click()
    app.run()
    assert app.session_state["selected_ticket_id"] == 1

    app.sidebar.button(key="logout").click()
    app.run()

    assert "selected_ticket_id" not in app.session_state
    assert "ticket_filters" not in app.session_state

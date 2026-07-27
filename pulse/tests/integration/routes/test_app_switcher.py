# sparQ — Copyright (c) 2025-2026 sparQ Software LLC. Licensed under AGPL-3.0.

# -----------------------------------------------------------------------------
# Suite App Switcher — header rendering
#
# The switcher lives in the shared content header, so it renders on every
# authenticated desktop page. /tasks/ is the probe: it returns 200 with the
# full shell on a plain seeded workspace.
# -----------------------------------------------------------------------------

import re

import pytest

SHELL_URL = "/tasks/"


# The switcher's classes are unique to it, so matching on them scopes these
# assertions to the switcher without fragile substring slicing of the shell.
_TILE_NAME_RE = re.compile(r'app-switcher-tile-name">([^<]+)<')
_TILE_LINK_RE = re.compile(r'<a href="([^"]*)"\s+class="app-switcher-tile')
_SOON_TILE_RE = re.compile(r'<div class="app-switcher-tile is-soon"')


def _tile_names(body: str) -> list[str]:
    """Return the product names rendered as tiles, in display order."""
    assert 'class="app-switcher-grid"' in body, "switcher grid not rendered"
    return _TILE_NAME_RE.findall(body)


@pytest.mark.integration
class TestAppSwitcherRendering:
    """Tests for the suite app switcher in the content header."""

    def test_switcher_renders_for_authenticated_user(self, app, seeded_workspace):
        with app.app_context():
            resp = seeded_workspace["client"].get(SHELL_URL)
            assert resp.status_code == 200
            assert b"app-switcher-panel" in resp.data

    def test_trigger_uses_css_dot_grid(self, app, seeded_workspace):
        """The button is a 3x3 dot grid drawn in CSS, not a FontAwesome glyph."""
        with app.app_context():
            resp = seeded_workspace["client"].get(SHELL_URL)
            assert resp.status_code == 200
            assert b'class="app-switcher-dots"' in resp.data

    def test_whole_suite_renders_by_default(self, app, seeded_workspace):
        from modules.base.core.models.suite_app import SUITE_APPS

        with app.app_context():
            resp = seeded_workspace["client"].get(SHELL_URL)
            assert resp.status_code == 200
            assert _tile_names(resp.data.decode()) == [a.name for a in SUITE_APPS]

    def test_core_product_is_the_only_link(self, app, seeded_workspace):
        """Exactly one tile is an anchor; the other five are inert divs."""
        with app.app_context():
            resp = seeded_workspace["client"].get(SHELL_URL)
            assert resp.status_code == 200
            body = resp.data.decode()
            assert _TILE_LINK_RE.findall(body) == ["/dashboard/"]
            assert len(_SOON_TILE_RE.findall(body)) == 5

    def test_core_tile_href_matches_the_endpoint(self, app, seeded_workspace):
        """The href comes from url_for, not a hardcoded path in the catalog."""
        from flask import url_for

        with app.app_context():
            resp = seeded_workspace["client"].get(SHELL_URL)
            with app.test_request_context("/"):
                expected = url_for("dashboard_bp.index")
            assert _TILE_LINK_RE.findall(resp.data.decode()) == [expected]

    def test_disabled_product_absent_from_grid(self, app, seeded_workspace):
        """A removed product must not leak its name into the DOM at all."""
        with app.app_context():
            from modules.base.core.models.suite_app import SuiteAppSetting

            SuiteAppSetting.set_enabled("metrics", False)
            resp = seeded_workspace["client"].get(SHELL_URL)
            assert resp.status_code == 200
            names = _tile_names(resp.data.decode())
            assert "Metrics" not in names
            assert "Pulse" in names
            assert len(names) == 5

    def test_switcher_absent_for_anonymous_user(self, app):
        with app.app_context():
            resp = app.test_client().get("/login")
            assert b"app-switcher-panel" not in resp.data

    def test_switcher_costs_exactly_one_query(self, app, seeded_workspace):
        """The enablement map is memoized, so the switcher is 1 SELECT per page."""
        from sqlalchemy import event

        from system.db.database import db

        statements: list[str] = []

        def _capture(conn, cursor, statement, params, context, executemany):
            if "suite_app_setting" in statement:
                statements.append(" ".join(statement.split()))

        with app.app_context():
            event.listen(db.engine, "before_cursor_execute", _capture)
            try:
                resp = seeded_workspace["client"].get(SHELL_URL)
            finally:
                event.remove(db.engine, "before_cursor_execute", _capture)

            assert resp.status_code == 200
            assert len(statements) == 1, statements

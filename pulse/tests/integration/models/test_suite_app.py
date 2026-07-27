# sparQ — Copyright (c) 2025-2026 sparQ Software LLC. Licensed under AGPL-3.0.

import pytest


@pytest.mark.integration
class TestSuiteAppCatalog:
    """Tests for the code-controlled suite catalog."""

    def test_catalog_has_six_products(self, app):
        from modules.base.core.models.suite_app import SUITE_APPS

        assert len(SUITE_APPS) == 6

    def test_catalog_keys_are_unique(self, app):
        from modules.base.core.models.suite_app import SUITE_APPS

        keys = [a.key for a in SUITE_APPS]
        assert len(keys) == len(set(keys))

    def test_pulse_is_the_only_core_product(self, app):
        from modules.base.core.models.suite_app import SUITE_APPS

        core = [a for a in SUITE_APPS if a.is_core]
        assert [a.key for a in core] == ["pulse"]

    def test_pulse_is_available_and_others_are_not(self, app):
        from modules.base.core.models.suite_app import SUITE_APPS, get_suite_app

        assert get_suite_app("pulse").is_available is True
        for definition in SUITE_APPS:
            if definition.key != "pulse":
                assert definition.is_available is False, definition.key

    def test_unreleased_products_have_no_endpoint(self, app):
        """No endpoint means the tile can never render an href."""
        from modules.base.core.models.suite_app import SUITE_APPS

        for definition in SUITE_APPS:
            if not definition.is_available:
                assert definition.url_endpoint is None, definition.key

    def test_core_endpoint_resolves(self, app):
        """The catalog stores an endpoint, not a hardcoded path."""
        from flask import url_for

        from modules.base.core.models.suite_app import get_suite_app

        pulse = get_suite_app("pulse")
        assert pulse.url_endpoint == "dashboard_bp.index"
        with app.test_request_context("/"):
            assert url_for(pulse.url_endpoint) == "/dashboard/"

    def test_get_suite_app_unknown_key(self, app):
        from modules.base.core.models.suite_app import get_suite_app

        assert get_suite_app("nope") is None

    def test_definitions_are_immutable(self, app):
        import dataclasses

        from modules.base.core.models.suite_app import get_suite_app

        with pytest.raises(dataclasses.FrozenInstanceError):
            get_suite_app("pulse").name = "Hacked"


@pytest.mark.integration
class TestSuiteAppSetting:
    """Tests for per-installation suite enablement."""

    def test_every_product_is_enabled_by_default(self, app, db_session):
        """The switcher shows the whole suite until an operator removes one."""
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            result = SuiteAppSetting.get_enabled_map()
            assert set(result) == {a.key for a in SUITE_APPS}
            assert all(result.values()), result

    def test_create_sample_data_seeds_all(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.create_sample_data()
            assert SuiteAppSetting.query.count() == len(SUITE_APPS)

    def test_create_sample_data_is_idempotent(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.create_sample_data()
            SuiteAppSetting.create_sample_data()
            assert SuiteAppSetting.query.count() == len(SUITE_APPS)

    def test_create_sample_data_seeds_everything_enabled(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.create_sample_data()
            rows = {r.app_key: r.is_enabled for r in SuiteAppSetting.query.all()}
            assert all(rows.values()), rows

    def test_create_sample_data_preserves_operator_choice(self, app, db_session):
        """Re-seeding on a later boot must not resurrect a removed product."""
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.create_sample_data()
            SuiteAppSetting.set_enabled("signals", False)
            SuiteAppSetting.create_sample_data()
            assert SuiteAppSetting.is_enabled_key("signals") is False

    def test_disabling_creates_row(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            row = SuiteAppSetting.set_enabled("metrics", False)
            assert row.app_key == "metrics"
            assert row.is_enabled is False
            assert SuiteAppSetting.is_enabled_key("metrics") is False

    def test_set_enabled_updates_existing_row(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.set_enabled("metrics", False)
            SuiteAppSetting.set_enabled("metrics", True)
            assert SuiteAppSetting.query.filter_by(app_key="metrics").count() == 1
            assert SuiteAppSetting.is_enabled_key("metrics") is True

    def test_toggle_flips_state(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            assert SuiteAppSetting.is_enabled_key("stage") is True
            SuiteAppSetting.toggle("stage")
            assert SuiteAppSetting.is_enabled_key("stage") is False
            SuiteAppSetting.toggle("stage")
            assert SuiteAppSetting.is_enabled_key("stage") is True

    def test_set_enabled_rejects_unknown_key(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            with pytest.raises(ValueError, match="Unknown suite app"):
                SuiteAppSetting.set_enabled("bogus", True)

    def test_unknown_key_creates_no_row(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            with pytest.raises(ValueError):
                SuiteAppSetting.set_enabled("bogus", True)
            assert SuiteAppSetting.query.filter_by(app_key="bogus").count() == 0

    def test_core_product_cannot_be_disabled(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            with pytest.raises(ValueError, match="core app"):
                SuiteAppSetting.set_enabled("pulse", False)
            assert SuiteAppSetting.is_enabled_key("pulse") is True

    def test_core_product_stays_enabled_even_if_row_says_otherwise(self, app, db_session):
        """A stale/hand-edited row must not be able to hide the core product."""
        from system.db.database import db

        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            db.session.add(SuiteAppSetting(app_key="pulse", is_enabled=False))
            db.session.commit()
            SuiteAppSetting.invalidate_cache()
            assert SuiteAppSetting.is_enabled_key("pulse") is True

    def test_unknown_key_is_not_enabled(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            assert SuiteAppSetting.is_enabled_key("bogus") is False

    def test_enabled_count(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            assert SuiteAppSetting.get_enabled_count() == len(SUITE_APPS)
            SuiteAppSetting.set_enabled("signals", False)
            assert SuiteAppSetting.get_enabled_count() == len(SUITE_APPS) - 1


@pytest.mark.integration
class TestSuiteAppDisplay:
    """Tests for the flat dicts handed to templates."""

    def test_catalog_for_display_shape(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            rows = SuiteAppSetting.get_catalog_for_display()
            assert len(rows) == len(SUITE_APPS)
            expected = {
                "key", "name", "tagline", "icon_class", "status",
                "url_endpoint", "is_core", "is_available", "enabled",
            }
            assert set(rows[0]) == expected

    def test_catalog_for_display_preserves_order(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            rows = SuiteAppSetting.get_catalog_for_display()
            assert [r["key"] for r in rows] == [a.key for a in SUITE_APPS]

    def test_catalog_for_display_includes_disabled(self, app, db_session):
        """The MSA console needs every product, including removed ones."""
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.set_enabled("signals", False)
            rows = SuiteAppSetting.get_catalog_for_display()
            assert len(rows) == len(SUITE_APPS)
            assert next(r for r in rows if r["key"] == "signals")["enabled"] is False

    def test_switcher_shows_whole_suite_by_default(self, app, db_session):
        from modules.base.core.models.suite_app import SUITE_APPS, SuiteAppSetting

        with app.app_context():
            keys = [a["key"] for a in SuiteAppSetting.get_switcher_apps()]
            assert keys == [a.key for a in SUITE_APPS]

    def test_switcher_excludes_disabled(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            SuiteAppSetting.set_enabled("metrics", False)
            keys = [a["key"] for a in SuiteAppSetting.get_switcher_apps()]
            assert "metrics" not in keys
            assert "pulse" in keys

    def test_only_core_product_is_available(self, app, db_session):
        """Exactly one tile is a link; the rest render as inert Soon tiles."""
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            rows = SuiteAppSetting.get_switcher_apps()
            available = [r["key"] for r in rows if r["is_available"]]
            assert available == ["pulse"]

    def test_enabled_map_is_request_cached(self, app, db_session):
        """Second read in the same request context must not re-query."""
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.test_request_context("/"):
            first = SuiteAppSetting.get_enabled_map()
            second = SuiteAppSetting.get_enabled_map()
            assert first is second

    def test_set_enabled_invalidates_cache(self, app, db_session):
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.test_request_context("/"):
            assert SuiteAppSetting.get_enabled_map()["metrics"] is True
            SuiteAppSetting.set_enabled("metrics", False)
            assert SuiteAppSetting.get_enabled_map()["metrics"] is False

    def test_no_caching_outside_request_context(self, app, db_session):
        """A long-lived app context (scheduler, CLI) must always read fresh."""
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            assert SuiteAppSetting.get_enabled_map()["stage"] is True
            SuiteAppSetting.set_enabled("stage", False)
            assert SuiteAppSetting.get_enabled_map()["stage"] is False

    def test_reads_work_without_request_context(self, app, db_session):
        """Schedulers and CLI scripts have no `g` — reads must still work."""
        from modules.base.core.models.suite_app import SuiteAppSetting

        with app.app_context():
            assert SuiteAppSetting.get_enabled_map()["pulse"] is True

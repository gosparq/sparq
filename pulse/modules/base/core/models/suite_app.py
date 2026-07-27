# -----------------------------------------------------------------------------
# sparQ - Suite App Model
#
# Copyright (c) 2025-2026 sparQ Software LLC. Licensed under AGPL-3.0.
# -----------------------------------------------------------------------------

"""The sparQ suite catalog and its per-instance enablement state.

The suite is the set of sparQ products (Pulse, Metrics, Stage, Knowledge,
Onboarding, Signals) surfaced in the header app switcher. The catalog itself is
code-controlled — adding a product requires a release — so it lives in
``SUITE_APPS`` as frozen dataclasses. Which of those products appear on a given
installation is operator-controlled, so that state lives in the
``suite_app_setting`` table and is toggled from the MSA console.

This is the hybrid enum + lookup-table pattern from
``blueprint/patterns/database.md``: fixed definitions in code, customizable
display state in the database.

Every product ships **enabled by default** — the switcher is a roadmap the whole
suite is visible in, and unreleased products render as inert "Soon" tiles. The
MSA console is therefore a way to *remove* products from an installation, not a
way to opt into them.

Example:
    Read the catalog with enablement applied::

        from modules.base.core.models.suite_app import SuiteAppSetting

        for app in SuiteAppSetting.get_catalog_for_display():
            print(app["name"], app["enabled"], app["is_available"])
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from flask import g, has_request_context

from system.db.database import db
from system.db.decorators import ModelRegistry


class SuiteAppStatus(enum.Enum):
    """Delivery stage of a suite product.

    Only ``ACTIVE`` products are reachable; everything else renders as a
    "Soon" tile in the app switcher.
    """

    ACTIVE = "active"
    PLANNED = "planned"
    FUTURE = "future"


@dataclass(frozen=True)
class SuiteAppDef:
    """A single product in the sparQ suite catalog.

    Attributes:
        key: Stable identifier used as the database key. Never rename.
        name: Product name, shown after the "sparQ" wordmark.
        tagline: One-line English description. Used as the translation key —
            templates render it through ``_()``.
        icon_class: FontAwesome classes for the tile glyph.
        status: Delivery stage — drives whether the tile is reachable.
        url_endpoint: Flask endpoint for shipped products, ``None`` for
            unreleased ones. Resolved with ``url_for`` at render time so the
            catalog never hardcodes a URL prefix.
        is_core: True for the product this installation *is*. Core products
            are always enabled and cannot be toggled off.
    """

    key: str
    name: str
    tagline: str
    icon_class: str
    status: SuiteAppStatus
    url_endpoint: str | None
    is_core: bool

    @property
    def is_available(self) -> bool:
        """Whether the product is shipped and has somewhere to navigate to."""
        return self.status is SuiteAppStatus.ACTIVE and bool(self.url_endpoint)


# Catalog order is display order in the switcher grid.
SUITE_APPS: tuple[SuiteAppDef, ...] = (
    SuiteAppDef(
        key="pulse",
        name="Pulse",
        tagline="Tactical project management, derived from GitHub.",
        icon_class="fas fa-bolt",
        status=SuiteAppStatus.ACTIVE,
        url_endpoint="dashboard_bp.index",
        is_core=True,
    ),
    SuiteAppDef(
        key="metrics",
        name="Metrics",
        tagline="DORA, SPACE, DevEx, and AI-adoption signals.",
        icon_class="fas fa-chart-column",
        status=SuiteAppStatus.PLANNED,
        url_endpoint=None,
        is_core=False,
    ),
    SuiteAppDef(
        key="stage",
        name="Stage",
        tagline="Services, owners, APIs, and docs auto-built from GitHub.",
        icon_class="fas fa-sitemap",
        status=SuiteAppStatus.PLANNED,
        url_endpoint=None,
        is_core=False,
    ),
    SuiteAppDef(
        key="knowledge",
        name="Knowledge",
        tagline="Organizational memory. Why a decision was made, who owns what.",
        icon_class="fas fa-book-open",
        status=SuiteAppStatus.PLANNED,
        url_endpoint=None,
        is_core=False,
    ),
    SuiteAppDef(
        key="onboarding",
        name="Onboarding",
        tagline="New-hire ramp auto-generated from the service catalog.",
        icon_class="fas fa-rocket",
        status=SuiteAppStatus.FUTURE,
        url_endpoint=None,
        is_core=False,
    ),
    SuiteAppDef(
        key="signals",
        name="Signals",
        tagline="Incidents, runbooks, and engineering scorecards.",
        icon_class="fas fa-shield-halved",
        status=SuiteAppStatus.FUTURE,
        url_endpoint=None,
        is_core=False,
    ),
)

SUITE_APPS_BY_KEY: dict[str, SuiteAppDef] = {app.key: app for app in SUITE_APPS}

# Products are offered unless an operator explicitly removes them.
DEFAULT_ENABLED = True

_CACHE_ATTR = "_suite_app_enabled_map"


def get_suite_app(key: str) -> SuiteAppDef | None:
    """Return the catalog definition for a key, or None if unknown.

    Args:
        key: Suite app key (e.g. ``"metrics"``).

    Returns:
        The matching definition, or None.
    """
    return SUITE_APPS_BY_KEY.get(key)


@ModelRegistry.register
class SuiteAppSetting(db.Model):
    """Per-installation enablement for one suite product.

    Server-wide and deliberately **not** tenant-scoped: which products the
    suite offers is a property of the deployment, not of an organization or
    workspace, and it is edited from the MSA console which has no tenant
    context. This mirrors ``InstanceSettings``. Per
    ``blueprint/patterns/database.md`` §Tenant Isolation, the opt-out from
    ``OrganizationMixin`` is intentional and recorded here rather than left
    implicit.
    """

    __tablename__ = "suite_app_setting"

    id = db.Column(db.Integer, primary_key=True)
    app_key = db.Column(db.String(50), nullable=False, unique=True)
    is_enabled = db.Column(db.Boolean, nullable=False, default=DEFAULT_ENABLED)
    # Column set matches InstanceSettings deliberately. Note there is no
    # migrations/ directory in this repo: db.create_all() creates missing
    # tables but never ALTERs existing ones. Adding a column here therefore
    # needs (a) an "ALTER TABLE ... ADD COLUMN IF NOT EXISTS" entry in the
    # patch block in system/startup/database.py — which is PostgreSQL-only —
    # and (b) a `make reset` for SQLite devs, whose existing table is
    # otherwise left without the column and errors on every SELECT.
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # -------------------------------------------------------------------------
    # Cache helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _read_cache() -> dict[str, bool] | None:
        """Return the request-cached enablement map, if present.

        Only caches inside a request. A scheduler or CLI script holding a
        long-lived app context would otherwise pin the map for its whole
        lifetime and never observe an MSA toggle.
        """
        if not has_request_context():
            return None
        cached = getattr(g, _CACHE_ATTR, None)
        return cached if isinstance(cached, dict) else None

    @staticmethod
    def _write_cache(value: dict[str, bool] | None) -> None:
        """Store (or clear) the request-cached enablement map."""
        if has_request_context():
            setattr(g, _CACHE_ATTR, value)

    @classmethod
    def invalidate_cache(cls) -> None:
        """Drop the request-level enablement cache after a write."""
        cls._write_cache(None)

    # -------------------------------------------------------------------------
    # Queries
    # -------------------------------------------------------------------------

    @classmethod
    def get_enabled_map(cls) -> dict[str, bool]:
        """Return ``{app_key: is_enabled}`` for every catalog product.

        Issues a single SELECT and memoizes it on ``g`` for the request, since
        the header renders on every authenticated page. Products with no row
        yet fall back to :data:`DEFAULT_ENABLED`; core products are always
        enabled regardless of what is stored.

        Returns:
            Enablement keyed by suite app key, covering all of ``SUITE_APPS``.
        """
        cached = cls._read_cache()
        if cached is not None:
            return cached

        stored = {row.app_key: bool(row.is_enabled) for row in cls.query.all()}
        result = {
            app.key: True if app.is_core else stored.get(app.key, DEFAULT_ENABLED)
            for app in SUITE_APPS
        }
        cls._write_cache(result)
        return result

    @classmethod
    def is_enabled_key(cls, key: str) -> bool:
        """Whether a suite product is enabled on this installation.

        Args:
            key: Suite app key.

        Returns:
            True if enabled. Unknown keys return False.
        """
        return cls.get_enabled_map().get(key, False)

    @classmethod
    def get_catalog_for_display(cls) -> list[dict[str, Any]]:
        """Return the full catalog as flat dicts for templates.

        Templates never traverse the ORM — they render these dicts. Includes
        disabled products so the MSA console can offer them; the app switcher
        filters to enabled ones via :meth:`get_switcher_apps`.

        Returns:
            One dict per catalog product, in display order.
        """
        enabled = cls.get_enabled_map()
        return [
            {
                "key": app.key,
                "name": app.name,
                "tagline": app.tagline,
                "icon_class": app.icon_class,
                "status": app.status.value,
                "url_endpoint": app.url_endpoint,
                "is_core": app.is_core,
                "is_available": app.is_available,
                "enabled": enabled.get(app.key, False),
            }
            for app in SUITE_APPS
        ]

    @classmethod
    def get_switcher_apps(cls) -> list[dict[str, Any]]:
        """Return only the products that should appear in the app switcher.

        Returns:
            Enabled products in display order.
        """
        return [app for app in cls.get_catalog_for_display() if app["enabled"]]

    @classmethod
    def get_enabled_count(cls) -> int:
        """Number of catalog products currently offered on this installation.

        Returns:
            Count of enabled products.
        """
        return sum(1 for value in cls.get_enabled_map().values() if value)

    # -------------------------------------------------------------------------
    # Mutations
    # -------------------------------------------------------------------------

    @classmethod
    def set_enabled(cls, key: str, enabled: bool) -> SuiteAppSetting:
        """Enable or disable a suite product for this installation.

        Args:
            key: Suite app key from the catalog.
            enabled: Desired state.

        Returns:
            The persisted row.

        Raises:
            ValueError: If the key is not in the catalog, or if the product is
                a core product (core products cannot be turned off).
        """
        definition = get_suite_app(key)
        if definition is None:
            raise ValueError(f"Unknown suite app: {key}")
        if definition.is_core and not enabled:
            raise ValueError(f"{definition.name} is a core app and cannot be disabled")

        row = cls.query.filter_by(app_key=key).first()
        if row is None:
            row = cls(app_key=key, is_enabled=enabled)
            db.session.add(row)
        else:
            row.is_enabled = enabled

        # Two concurrent MSA writes for the same unseeded key both miss above
        # and race on the app_key unique constraint. Roll back so the loser
        # doesn't leave a dirty session behind.
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        cls.invalidate_cache()
        return row

    @classmethod
    def toggle(cls, key: str) -> SuiteAppSetting:
        """Flip a suite product's enablement.

        Args:
            key: Suite app key from the catalog.

        Returns:
            The persisted row.

        Raises:
            ValueError: If the key is unknown or the product is a core product.
        """
        return cls.set_enabled(key, not cls.is_enabled_key(key))

    # -------------------------------------------------------------------------
    # Seeding
    # -------------------------------------------------------------------------

    @classmethod
    def create_sample_data(cls) -> None:
        """Seed a row for every catalog product, if missing.

        Idempotent — safe to call on every boot. Every product is seeded
        enabled so a fresh install shows the whole suite; operators remove
        what they don't want from the MSA console.
        """
        existing = {row.app_key for row in cls.query.all()}
        added = False
        for app in SUITE_APPS:
            if app.key in existing:
                continue
            db.session.add(cls(app_key=app.key, is_enabled=DEFAULT_ENABLED))
            added = True
        if not added:
            return
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        cls.invalidate_cache()

# -----------------------------------------------------------------------------
# sparQ
#
# Description:
#     Core module class that implements the plugin system hooks and handles
#     route registration for the core functionality. Provides essential
#     application features and module management.
#
# Copyright (c) 2025-2026 sparQ Software LLC. Licensed under AGPL-3.0.
#
# -----------------------------------------------------------------------------

from system.module.hooks import hookimpl  # Updated import


class CoreModule:
    """Core module providing basic functionality"""

    @hookimpl
    def get_routes(self):
        """Get module routes"""
        from .controllers.routes import blueprint
        from .controllers.oauth_routes import blueprint as oauth_blueprint

        # push_routes.py shares the same blueprint as routes.py
        from .controllers import push_routes  # noqa: F401

        return [(blueprint, ""), (oauth_blueprint, "/auth/oauth")]

    @hookimpl
    def init_database(self) -> None:
        """Seed default data owned by core.

        Currently seeds the suite app catalog rows so the MSA console has
        concrete state to toggle. Reads degrade gracefully to catalog defaults
        if this never runs, so failures are logged rather than fatal.
        """
        try:
            from .models.suite_app import SuiteAppSetting

            SuiteAppSetting.create_sample_data()
        except Exception as e:
            import logging

            logging.getLogger(__name__).error(f"Suite app seed error: {e}")

    @hookimpl
    def register_ai_tools(self, registry):
        """Register AI tools for contact operations."""
        from .tools import create_contact, search_contacts, update_contact

        registry.register(create_contact)
        registry.register(update_contact)
        registry.register(search_contacts)

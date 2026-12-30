"""Read-only web UI served at /ui."""

from crossgraph.ui.views import configure_ui, register_http_ui, ui_enabled

__all__ = ["configure_ui", "register_http_ui", "ui_enabled"]

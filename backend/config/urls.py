"""Root URL configuration for Project Aegis."""

from django.contrib import admin
from django.urls import include, path

from .views import healthz

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/workspaces/", include("apps.workspaces.urls")),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/strategies/",
        include("apps.strategies.urls"),
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/backtests/",
        include("apps.backtesting.urls"),
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/paper/",
        include("apps.paper_trading.urls"),
    ),
    path("api/v1/instruments/", include("apps.markets.urls")),
]

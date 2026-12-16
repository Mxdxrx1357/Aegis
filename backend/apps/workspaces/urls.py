from django.urls import path

from .views import WorkspaceListCreateView

app_name = "workspaces"

urlpatterns = [
    path("", WorkspaceListCreateView.as_view(), name="list-create"),
]

"""Access-control matrix for every workspace-scoped API route (M7).

The resolver is walked at test time, so routes added later are covered
automatically. A signed-in outsider must get 404 for every method on every
workspace route, before request validation or object lookup. A viewer may read
but gets 403 on every state-changing write. A small allowlist of POST routes
is compute-only or personal read state and stays open to viewers.
"""

import re
import uuid

from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Comment, Membership
from apps.workspaces.services import add_member, create_workspace

WORKSPACE_PREFIX = "api/v1/workspaces/<uuid:workspace_id>/"
HTTP_METHODS = ("get", "post", "put", "patch", "delete")

# POST routes a read-only viewer may call: they compute a result without
# saving anything or mark the caller's own alert read state.
VIEWER_ALLOWED_WRITES = {
    "workspace-alert-read",
    "workspace-alert-read-all",
    "portfolio-simulate",
    "portfolio-optimize",
    "check-code",
}

# Write routes where a viewer's permission depends on the object, not only the
# role: an author may always delete their own comment. With a random id these
# routes must still refuse (404, or 403), never succeed or fail with a 500.
OWNERSHIP_SCOPED_WRITES = {"workspace-comment-delete"}


def iter_url_patterns(patterns=None, prefix=""):
    """Yield (route, pattern) for every URL pattern, recursing into includes."""
    entries = get_resolver().url_patterns if patterns is None else patterns
    for entry in entries:
        if isinstance(entry, URLPattern):
            yield prefix + str(entry.pattern), entry
        elif isinstance(entry, URLResolver):
            yield from iter_url_patterns(entry.url_patterns, prefix + str(entry.pattern))


def workspace_routes():
    """Return (route, name, view_class, methods) for workspace-scoped routes."""
    routes = []
    for route, pattern in iter_url_patterns():
        if not route.startswith(WORKSPACE_PREFIX):
            continue
        view_class = getattr(pattern.callback, "view_class", None)
        if view_class is None:
            continue
        methods = [method for method in HTTP_METHODS if hasattr(view_class, method)]
        routes.append((route, pattern.name or "", view_class, methods))
    return routes


def fill_route(route: str, workspace_id) -> str:
    """Substitute real workspace id and valid dummy ids for other parameters."""

    def replace(match):
        converter, name = match.group(1), match.group(2)
        if name == "workspace_id":
            return str(workspace_id)
        if converter == "uuid":
            return str(uuid.uuid4())
        if converter == "int":
            return "987654321"
        return "nonexistent"

    return re.sub(r"<(\w+):(\w+)>", replace, route)


class WorkspaceAccessMatrixTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="matrix-owner@example.com", password="x")
        self.viewer = User.objects.create_user(email="matrix-viewer@example.com", password="x")
        self.outsider = User.objects.create_user(email="matrix-outsider@example.com", password="x")
        self.workspace = create_workspace(name="Matrix Desk", owner=self.owner)
        add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.routes = workspace_routes()
        self.assertGreater(len(self.routes), 80, "resolver walk returned too few routes")

    def _client(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _call(self, client, method, path, *, data=None):
        if not path.startswith("/"):
            path = "/" + path
        if method == "get":
            return getattr(client, method)(path, data=data)
        return getattr(client, method)(
            path,
            data={} if data is None else data,
            format="json",
        )

    def test_outsider_gets_404_on_every_workspace_route_and_method(self):
        client = self._client(self.outsider)
        checked = 0
        for route, name, _view, methods in self.routes:
            path = fill_route(route, self.workspace.id)
            for method in methods:
                with self.subTest(route=route, name=name, method=method):
                    response = self._call(client, method, path)
                    self.assertEqual(
                        response.status_code,
                        404,
                        f"{method.upper()} {route} exposed {response.status_code} to a non-member",
                    )
                checked += 1
        self.assertGreater(checked, 110)

    def test_viewer_gets_403_on_every_state_changing_workspace_write(self):
        client = self._client(self.viewer)
        checked = 0
        for route, name, _view, methods in self.routes:
            if name in VIEWER_ALLOWED_WRITES or name in OWNERSHIP_SCOPED_WRITES:
                continue
            path = fill_route(route, self.workspace.id)
            for method in methods:
                if method == "get":
                    continue
                with self.subTest(route=route, name=name, method=method):
                    response = self._call(client, method, path)
                    self.assertEqual(
                        response.status_code,
                        403,
                        f"{method.upper()} {route} was not blocked for a viewer "
                        f"(got {response.status_code}: {getattr(response, 'data', None)})",
                    )
                checked += 1
        self.assertGreater(checked, 60)

    def test_viewer_allowed_post_routes_are_not_denied_by_role(self):
        client = self._client(self.viewer)
        seen = set()
        for route, name, _view, methods in self.routes:
            if name not in VIEWER_ALLOWED_WRITES or "post" not in methods:
                continue
            seen.add(name)
            with self.subTest(route=route, name=name):
                response = self._call(client, "post", fill_route(route, self.workspace.id))
                self.assertNotEqual(
                    response.status_code,
                    403,
                    f"POST {route} should stay open to viewers",
                )
                self.assertLess(response.status_code, 500)
        self.assertEqual(seen, VIEWER_ALLOWED_WRITES)

    def test_every_allowlisted_viewer_write_still_exists(self):
        names = {
            name
            for _route, name, _view, methods in self.routes
            if "post" in methods or "delete" in methods
        }
        self.assertLessEqual(VIEWER_ALLOWED_WRITES, names)
        self.assertLessEqual(OWNERSHIP_SCOPED_WRITES, names)

    def test_viewer_gets_403_or_404_on_random_comment_delete(self):
        client = self._client(self.viewer)
        for route, name, _view, methods in self.routes:
            if name not in OWNERSHIP_SCOPED_WRITES or "delete" not in methods:
                continue
            with self.subTest(route=route):
                response = client.delete("/" + fill_route(route, self.workspace.id))
                self.assertIn(response.status_code, (403, 404))

    def test_viewer_can_only_delete_own_comment_within_workspace(self):
        target_id = uuid.uuid4()
        owner_comment = Comment.objects.create(
            workspace=self.workspace,
            author=self.owner,
            target_type=Comment.TargetType.STRATEGY_VERSION,
            target_id=target_id,
            body="Owner note",
        )
        viewer_comment = Comment.objects.create(
            workspace=self.workspace,
            author=self.viewer,
            target_type=Comment.TargetType.STRATEGY_VERSION,
            target_id=target_id,
            body="Viewer note",
        )
        other_owner = User.objects.create_user(
            email="matrix-other-owner@example.com", password="x"
        )
        other_workspace = create_workspace(name="Other Desk", owner=other_owner)
        other_comment = Comment.objects.create(
            workspace=other_workspace,
            author=self.viewer,
            target_type=Comment.TargetType.STRATEGY_VERSION,
            target_id=target_id,
            body="Elsewhere",
        )
        client = self._client(self.viewer)
        base = f"/api/v1/workspaces/{self.workspace.id}/comments/"
        self.assertEqual(
            client.delete(f"{base}{owner_comment.id}/").status_code, 403
        )
        self.assertEqual(
            client.delete(f"{base}{other_comment.id}/").status_code, 404
        )
        self.assertEqual(
            client.delete(f"{base}{viewer_comment.id}/").status_code, 204
        )
        self.assertFalse(Comment.objects.filter(pk=viewer_comment.id).exists())
        self.assertTrue(Comment.objects.filter(pk=owner_comment.id).exists())
        self.assertTrue(Comment.objects.filter(pk=other_comment.id).exists())

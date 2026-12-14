"""The scene and client routes over the real facade through TestClient."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.display_reply import DisplayReplied
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.compositions import TableComposition, TableCompositionSpec
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element import Element as WireElement
from punt_lux.wire.model.element_abc import Element as AbcElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.operations import RenderTableRequest
from punt_lux.wire.operations.query_clients import ClientList

from ._fakes import DEFAULT_CONNECTION, StubPort, make_client

if TYPE_CHECKING:
    from fastapi.testclient import TestClient
    from httpx import Response


def _scoped(local_id: str) -> SceneId:
    """The store key ``local_id`` composes to for the default identified caller."""
    return SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, local_id))


_TEXT = {"kind": "text", "id": "t1", "content": "hi"}
_TABLE_BODY = {
    "scene_id": "issues",
    "columns": ["ID", "Status"],
    "rows": [["1", "open"]],
    "filters": [{"type": "search", "column": [0]}],
}


def _render(client: TestClient, scene_id: str = "s1") -> Response:
    return cast(
        "Response",
        client.put(
            f"/scenes/{scene_id}",
            json={"scene_id": scene_id, "elements": [_TEXT]},
        ),
    )


def test_render_installs_a_scene() -> None:
    client = make_client()
    resp = _render(client)
    assert resp.status_code == 200
    assert resp.json()["scene_id"] == "s1"
    assert resp.json()["frame_generation"]["serial"] == 1


def test_render_rejects_a_body_scene_id_that_differs_from_the_path() -> None:
    # The path names the scene and is authoritative; a body naming a different
    # scene is a contradiction the route rejects rather than letting the body win.
    client = make_client()
    resp = client.put(
        "/scenes/path-id",
        json={"scene_id": "body-id", "elements": [_TEXT]},
    )
    assert resp.status_code == 422
    assert "path-id" in resp.json()["detail"]
    assert "body-id" in resp.json()["detail"]


def test_render_rejects_a_bad_layout_with_422() -> None:
    # FastAPI's own body-binding rejects the bad Literal before the operation
    # runs; the detail names the offending field.
    client = make_client()
    resp = client.put(
        "/scenes/s1",
        json={"scene_id": "s1", "elements": [], "layout": "diagonal"},
    )
    assert resp.status_code == 422
    assert any(part == "layout" for part in resp.json()["detail"][0]["loc"])


def test_render_rejects_a_duplicate_id_with_409() -> None:
    client = make_client()
    resp = client.put(
        "/scenes/s1",
        json={
            "scene_id": "s1",
            "elements": [
                {"kind": "text", "id": "dup", "content": "a"},
                {"kind": "text", "id": "dup", "content": "b"},
            ],
        },
    )
    assert resp.status_code == 409
    assert "duplicate" in resp.json()["detail"]


def test_update_applies_a_patch() -> None:
    client = make_client()
    client.put(
        "/scenes/s1",
        json={
            "scene_id": "s1",
            "elements": [
                {"kind": "collapsing_header", "id": "hdr", "label": "D", "open": False}
            ],
        },
    )
    resp = client.patch(
        "/scenes/s1", json={"patches": [{"id": "hdr", "set": {"open": True}}]}
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "kind": "ok",
        "scene_id": "s1",
        "frame_generation": None,
    }


def test_update_of_an_unknown_element_is_409() -> None:
    client = make_client()
    _render(client)
    resp = client.patch(
        "/scenes/s1", json={"patches": [{"id": "ghost", "set": {"content": "x"}}]}
    )
    assert resp.status_code == 409
    assert "ghost" in resp.json()["detail"]


def test_clear_returns_ok() -> None:
    client = make_client()
    _render(client)
    resp = client.delete("/scenes")
    assert resp.status_code == 200
    assert resp.json() == {"kind": "ok"}


def test_scene_scoped_delete_removes_only_the_named_scene() -> None:
    client = make_client()
    _render(client, "alpha")
    _render(client, "beta")
    resp = client.delete("/scenes/alpha")
    assert resp.status_code == 200
    assert [s["local_id"] for s in client.get("/scenes").json()["scenes"]] == ["beta"]


def test_scene_scoped_delete_of_an_unknown_scene_is_404() -> None:
    # A DELETE that removes nothing must not report 200 — an unknown id is not_found.
    client = make_client()
    assert client.delete("/scenes/ghost").status_code == 404


def test_list_scenes_reflects_a_rendered_scene() -> None:
    client = make_client()
    _render(client, "alpha")
    body = client.get("/scenes").json()
    assert [s["local_id"] for s in body["scenes"]] == ["alpha"]
    assert body["scenes"][0]["scene_id"] == str(_scoped("alpha"))
    owners = body["scenes"][0]["owners"]
    # The default client declared a cli identity named "rest-test"; the scene is
    # attributed to that declared identity, not to a bare connection string.
    assert len(owners) == 1
    assert owners[0]["identity"]["kind"] == "cli"
    assert owners[0]["identity"]["name"] == "rest-test"
    assert owners[0]["identity"]["repo"] == "/w/lux"


def test_anonymous_write_is_rejected_with_the_challenge() -> None:
    # The shutdown's end state: an identity-less write owns nothing, so it is
    # refused with a 401 carrying the identification challenge — and installs no scene.
    client = make_client(identity={})  # send no identity headers
    resp = _render(client, "anon")
    assert resp.status_code == 401
    assert "X-Lux-Identification-Required" in resp.headers
    # Nothing was installed: the refused write never reached the store.
    assert client.get("/scenes").json()["scenes"] == []


def test_identity_less_read_stays_open() -> None:
    # Reads own nothing, so an unidentified read is served, not challenged.
    client = make_client(identity={})
    resp = client.get("/scenes")
    assert resp.status_code == 200
    assert "X-Lux-Identification-Required" not in resp.headers


def test_blank_optional_header_is_treated_as_absent() -> None:
    # An empty or whitespace-only optional header must equal no header: identify
    # correctly rejects a blank repo, so passing "" through would 422 a valid
    # caller. The caller identifies successfully with repo left unset.
    client = make_client(
        identity={
            "X-Lux-Client-Kind": "cli",
            "X-Lux-Client-Name": "cli-tool",
            "X-Lux-Client-Repo": "   ",
        }
    )
    resp = _render(client, "blank-repo")
    assert resp.status_code == 200
    body = client.get("/scenes").json()
    owner = next(s for s in body["scenes"] if s["local_id"] == "blank-repo")["owners"][
        0
    ]
    assert owner["identity"]["name"] == "cli-tool"
    assert owner["identity"]["repo"] is None  # the blank header was dropped


def test_an_identified_writer_owns_its_scene_across_requests() -> None:
    # The derived connection is deterministic in the identity, so the same caller
    # can patch the scene it rendered — ownership holds across requests.
    client = make_client()
    _render(client, "mine")
    patch = client.patch(
        "/scenes/mine",
        json={"patches": [{"id": "t1", "set": {"content": "changed"}}]},
    )
    assert patch.status_code == 200  # the second request owns the first's scene


def test_render_without_a_frame_lands_framed_by_its_scene_id() -> None:
    # THE RULE inherited at the REST PUT surface: a body that names no frame still
    # installs a framed scene, visible as a frame named by the scene id.
    client = make_client()
    resp = client.put("/scenes/alpha", json={"scene_id": "alpha", "elements": [_TEXT]})
    assert resp.status_code == 200
    body = client.get("/scenes").json()
    assert body["scenes"][0]["frame_id"] == str(_scoped("alpha"))
    assert [f["frame_id"] for f in body["frames"]] == [str(_scoped("alpha"))]


def test_inspect_scene_returns_the_tree() -> None:
    client = make_client()
    _render(client)
    body = client.get("/scenes/s1").json()
    assert body["scene_id"] == "s1"
    assert body["elements"][0]["id"] == "t1"


def test_inspect_scene_want_geometry_binds_and_carries_the_painted_rects() -> None:
    # The want_geometry query param binds at the REST tier and drives the proxied
    # geometry read: the StubPort's block resolves to a present geometry with the
    # element's painted rect and the frame rect.
    geometry_reply = DisplayReplied(
        {
            "scene_id": "s1",
            "geometry": {
                "elements": {
                    "t1": {
                        "rect": {"x": 8.0, "y": 8.0, "width": 120.0, "height": 18.0},
                        "paint_sequence": 0,
                        "stack_index": 2,
                    }
                },
                "anonymous": {
                    "separator:1": {
                        "rect": {"x": 0.0, "y": 30.0, "width": 100.0, "height": 1.0},
                        "paint_sequence": 1,
                        "stack_index": 2,
                    }
                },
                "frame": {
                    "rect": {"x": 0.0, "y": 0.0, "width": 640.0, "height": 480.0},
                    "stack_index": 0,
                },
            },
        }
    )
    client = make_client(display_port=StubPort(geometry_reply))
    _render(client)
    body = client.get("/scenes/s1", params={"want_geometry": "true"}).json()
    assert body["geometry"]["kind"] == "present"
    assert body["geometry"]["elements"]["t1"] == {
        "rect": {"x": 8.0, "y": 8.0, "width": 120.0, "height": 18.0},
        "paint_sequence": 0,
        "stack_index": 2,
    }
    # The anonymous map crosses REST too, under its per-frame kind:sequence key.
    assert body["geometry"]["anonymous"]["separator:1"] == {
        "rect": {"x": 0.0, "y": 30.0, "width": 100.0, "height": 1.0},
        "paint_sequence": 1,
        "stack_index": 2,
    }
    assert body["geometry"]["frame"] == {
        "rect": {"x": 0.0, "y": 0.0, "width": 640.0, "height": 480.0},
        "stack_index": 0,
    }


def test_inspect_unknown_scene_is_404() -> None:
    client = make_client()
    assert client.get("/scenes/ghost").status_code == 404


def test_list_clients_is_empty_without_sessions() -> None:
    client = make_client()
    resp = client.get("/clients")
    assert resp.status_code == 200
    body = resp.json()
    assert (body["kind"], body["clients"]) == ("ok", [])
    assert body["hub_host"]  # the Hub's own fact, reported even with no client


def test_a_permanent_lease_survives_the_json_round_trip() -> None:
    """A daemon's lease never lapses, and the roster must still be readable.

    Written as a float, "never" is ``inf``: pydantic serialises it to ``null``
    and then refuses to read it back, so one permanent client cost every
    structured caller the whole response. The two states are two types now, and
    this drives the real route to prove it — serialise, and parse back.
    """
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    lifecycle.identify(
        ConnectionId("voxd"), ClientIdentity(kind="app", name="voxd"), UNOBSERVED
    )
    client = make_client(factory=factory)

    resp = client.get("/clients")

    assert resp.status_code == 200
    body = resp.json()
    assert body["clients"][0]["lease"] == {"kind": "permanent"}
    # The response a structured client reads: it must parse back into the model.
    assert ClientList.model_validate(body).clients[0].lease.rendered() == "permanent"


def test_an_expiring_lease_round_trips_with_its_length() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    lifecycle.identify(
        ConnectionId("applet"),
        ClientIdentity(
            kind="applet", name="lux · lux · #4b97 · lux-beads", repo="/w/lux"
        ),
        UNOBSERVED,
    )
    client = make_client(factory=factory)

    body = client.get("/clients").json()

    assert body["clients"][0]["lease"] == {"kind": "expiring", "seconds": 60.0}
    assert ClientList.model_validate(body).clients[0].lease.rendered() == "1m 00s"


def test_a_non_owning_rest_call_creates_no_phantom_client() -> None:
    # Removing the pub-sub routes removed the only path that called ensure_writer
    # for the REST scope, so a REST call that owns no scene must not surface as a
    # Hub session. (A render legitimately makes the scope a scene owner; a bare
    # read must not.) list_clients stays empty after non-owning calls.
    client = make_client()
    client.get("/menus")
    client.get("/scenes")
    assert client.get("/clients").json()["clients"] == []


def test_render_table_route_installs_the_live_composition() -> None:
    # The MCP surface's show_table works because render_table CONSTRUCTS the
    # composition (its filter handlers + FilteredTableModel) server-side. REST now
    # offers the same, so a REST-pushed composed table has live chrome.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    client = make_client(factory=factory)
    resp = client.put("/scenes/issues/table", json=_TABLE_BODY)
    assert resp.status_code == 200
    search = cast(
        "AbcElement", store.resolve(_scoped("issues"), ElementId("table-search"))
    )
    # the search input carries the composition's SearchFilterHandler on top of its
    # built-in value mirror — two ValueChanged handlers, live chrome.
    assert search.handler_count(ValueChanged) == 2


def test_replacing_a_composed_scene_does_not_leak_the_old_model() -> None:
    # The poller re-pushes every ~3s, replacing the scene each time. Each push
    # builds fresh elements + FilteredTableModel + observers; the old ones — a
    # table<->model observer CYCLE — must die with the replace, not accumulate.
    import gc
    import weakref

    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    client = make_client(factory=factory)
    client.put("/scenes/issues/table", json=_TABLE_BODY)
    old_table = store.resolve(_scoped("issues"), ElementId("table"))
    ref = weakref.ref(old_table)
    del old_table
    client.put("/scenes/issues/table", json=_TABLE_BODY)  # replace with fresh build
    gc.collect()
    assert ref() is None, "the replaced table (and its observer cycle) leaked"


def test_beads_board_request_installs_live_chrome_through_the_table_route() -> None:
    # `lux show beads` builds a RenderTableRequest; through the /table route the
    # Hub CONSTRUCTS the composition, so the beads board's search box, status/type
    # combos, and detail are live — the fix for the dead-chrome defect where the
    # generic render route decoded a pre-composed tree with built-in handlers only.
    from punt_lux.beads.beads_board import BeadsBoard
    from punt_lux.beads.beads_result import BeadsRows

    issues = [
        {
            "id": "b-1",
            "title": "one",
            "status": "open",
            "priority": 1,
            "issue_type": "bug",
            "description": "d",
            "owner": "a",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
        }
    ]
    request = BeadsBoard("beads-proj", "Beads: proj").request(BeadsRows.of(issues))
    assert isinstance(request, RenderTableRequest)  # issues yield a table, not text
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    client = make_client(factory=factory)
    resp = client.put("/scenes/beads-proj/table", json=request.model_dump())
    assert resp.status_code == 200
    scene = _scoped("beads-proj")
    # The composed chrome is present as real elements, not a lone dead table.
    for element_id in ("table-search", "table", "table-detail"):
        assert store.resolve(scene, ElementId(element_id)) is not None
    search = cast("AbcElement", store.resolve(scene, ElementId("table-search")))
    # The search input carries the composition's live SearchFilterHandler on top
    # of its built-in value mirror — two ValueChanged handlers, live chrome.
    assert search.handler_count(ValueChanged) == 2


def test_render_table_route_rejects_a_body_scene_id_that_differs() -> None:
    client = make_client()
    resp = client.put("/scenes/path-id/table", json={**_TABLE_BODY, "scene_id": "body"})
    assert resp.status_code == 422
    assert "path-id" in resp.json()["detail"]


def test_generic_render_of_composed_json_loses_the_composition_handlers() -> None:
    # The defect (owner 'rest', HubDisplay.replace_scene): pushing a composition as
    # wire JSON through the generic render decodes it with built-in handlers only —
    # the constructed filter handlers are not wire-expressible. The /table route is
    # the fix; this pins the contrast that motivates it.
    roots = TableComposition.build(
        TableCompositionSpec(
            columns=("ID", "Status"),
            rows=(("1", "open"),),
            filters=({"type": "search", "column": [0]},),
        )
    )
    wire = [cast("WireElement", r).to_dict() for r in roots]
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    client = make_client(factory=factory)
    resp = client.put("/scenes/issues", json={"scene_id": "issues", "elements": wire})
    assert resp.status_code == 200
    search = cast(
        "AbcElement", store.resolve(_scoped("issues"), ElementId("table-search"))
    )
    # The constructed SearchFilterHandler was stripped on decode — dead chrome.
    assert search.handler_count(ValueChanged) < 2


def test_list_clients_reports_the_hosts_and_matches_the_library_read() -> None:
    """DES-087: the REST roster carries the same host fields the library reads.

    One engine read, four surfaces: the route must serialise exactly what the
    operations facade returns, so a field one surface drops is caught here.
    """
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    factory.lifecycle.identify(
        ConnectionId("voxd"),
        ClientIdentity(kind="app", name="voxd"),
        ClientHost("127.0.0.1"),
    )
    client = make_client(factory=factory)

    body = client.get("/clients").json()

    (reported,) = body["clients"]
    assert reported["client_hosts"] == ["127.0.0.1"]
    assert "hub_host" not in reported
    assert isinstance(body["hub_host"], str)
    assert body["hub_host"]
    assert ClientList.model_validate(body).clients[0].client_hosts == ("127.0.0.1",)

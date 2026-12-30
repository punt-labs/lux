"""Request/response messages — introspect, list scenes, screenshot, query."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Self

__all__ = [
    "IntrospectRequest",
    "IntrospectResponse",
    "ListScenesRequest",
    "ListScenesResponse",
    "QueryRequest",
    "QueryResponse",
    "register_codecs",
]


@dataclass(frozen=True, slots=True)
class IntrospectRequest:
    """Request the element tree for a scene."""

    scene_id: str
    type: Literal["introspect_request"] = "introspect_request"


@dataclass(frozen=True, slots=True)
class IntrospectResponse:
    """Response with the scene's element tree."""

    scene_id: str
    elements: list[dict[str, Any]] = field(
        default_factory=lambda: list[dict[str, Any]]()
    )
    type: Literal["introspect_response"] = "introspect_response"
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ListScenesRequest:
    """Request the list of active scenes and frames."""

    type: Literal["list_scenes_request"] = "list_scenes_request"


@dataclass(frozen=True, slots=True)
class ListScenesResponse:
    """Response with active scenes and frames."""

    scenes: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())
    frames: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())
    type: Literal["list_scenes_response"] = "list_scenes_response"
    # PY-TS-14: absence is the contract, as for IntrospectResponse: a failed listing
    # says so, and is never an empty success.
    error: str | None = None

    def __post_init__(self) -> None:
        """Refuse a response that reports a failure and lists scenes too."""
        if self.error is not None and (self.scenes or self.frames):
            msg = (
                "a list_scenes response carries an error or what it listed, "
                f"not both: {self.error!r} with {len(self.scenes)} scene(s) "
                f"and {len(self.frames)} frame(s)"
            )
            raise ValueError(msg)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the listing, including an error only on failure."""
        d: dict[str, Any] = {
            "type": self.type,
            "scenes": self.scenes,
            "frames": self.frames,
        }
        if self.error is not None:
            d["error"] = self.error
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ListScenesResponse:
        """Read the wire form; raises ``ValueError`` for an error beside scenes."""
        return cls(
            scenes=d.get("scenes", []),
            frames=d.get("frames", []),
            error=d.get("error"),
        )


@dataclass(frozen=True, slots=True)
class QueryRequest:
    """Generic introspection/control request.

    ``id`` is the number the answer echoes: it rises with every query a sender
    writes on one connection.
    """

    method: str
    # Any: each method takes its own parameters.
    params: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())
    type: Literal["query_request"] = "query_request"
    id: int = field(kw_only=True)

    def answered(self, result: dict[str, Any]) -> QueryResponse:
        """Return the response carrying ``result`` under this query's number."""
        return QueryResponse(id=self.id, method=self.method, result=result)

    def failed(self, error: str) -> QueryResponse:
        """Return the response reporting ``error`` under this query's number."""
        return QueryResponse(id=self.id, method=self.method, error=error)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict, omitting empty parameters."""
        d: dict[str, Any] = {"type": self.type, "id": self.id, "method": self.method}
        if self.params:
            d["params"] = self.params
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict; raises for a missing or non-integer ``id``."""
        return cls(id=_query_number(d), method=d["method"], params=d.get("params", {}))


@dataclass(frozen=True, slots=True)
class QueryResponse:
    """Generic introspection/control response, under its query's ``id``."""

    method: str
    # Any: each method returns its own facts.
    result: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())
    type: Literal["query_response"] = "query_response"
    # PY-TS-14: absence is success; a failure says why.
    error: str | None = None
    id: int = field(kw_only=True)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict, including an error only on failure."""
        d: dict[str, Any] = {
            "type": self.type,
            "id": self.id,
            "method": self.method,
            "result": self.result,
        }
        if self.error is not None:
            d["error"] = self.error
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict; raises for a missing or non-integer ``id``."""
        return cls(
            id=_query_number(d),
            method=d["method"],
            result=d.get("result", {}),
            error=d.get("error"),
        )


def _query_number(d: dict[str, Any]) -> int:
    number = d["id"]
    if type(number) is not int:  # bool is an int to isinstance
        msg = f"{d['type']} id must be a whole number: {number!r}"
        raise ValueError(msg)
    return number


def _introspect_request_to_dict(m: IntrospectRequest) -> dict[str, Any]:
    return {"type": m.type, "scene_id": m.scene_id}


def _introspect_response_to_dict(m: IntrospectResponse) -> dict[str, Any]:
    d: dict[str, Any] = {
        "type": m.type,
        "scene_id": m.scene_id,
        "elements": m.elements,
    }
    if m.error is not None:
        d["error"] = m.error
    return d


def _list_scenes_request_to_dict(m: ListScenesRequest) -> dict[str, Any]:
    return {"type": m.type}


def _introspect_request_from_dict(d: dict[str, Any]) -> IntrospectRequest:
    return IntrospectRequest(scene_id=d["scene_id"])


def _introspect_response_from_dict(d: dict[str, Any]) -> IntrospectResponse:
    return IntrospectResponse(
        scene_id=d["scene_id"],
        elements=d.get("elements", []),
        error=d.get("error"),
    )


def _list_scenes_request_from_dict(_d: dict[str, Any]) -> ListScenesRequest:
    return ListScenesRequest()


_Register = Callable[
    [str, type, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], Any]],
    None,
]


def register_codecs(register: _Register) -> None:
    """Register this module's message codecs into a MessageRegistry."""
    register(
        "introspect_request",
        IntrospectRequest,
        _introspect_request_to_dict,
        _introspect_request_from_dict,
    )
    register(
        "introspect_response",
        IntrospectResponse,
        _introspect_response_to_dict,
        _introspect_response_from_dict,
    )
    register(
        "list_scenes_request",
        ListScenesRequest,
        _list_scenes_request_to_dict,
        _list_scenes_request_from_dict,
    )
    register(
        "list_scenes_response",
        ListScenesResponse,
        ListScenesResponse.to_dict,
        ListScenesResponse.from_dict,
    )
    register(
        "query_request", QueryRequest, QueryRequest.to_dict, QueryRequest.from_dict
    )
    register(
        "query_response",
        QueryResponse,
        QueryResponse.to_dict,
        QueryResponse.from_dict,
    )

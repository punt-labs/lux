"""Bounded JSON envelopes and typed failure metadata for control replies."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast

from punt_lux.wire.stream.control_fields import ControlError, ControlFields
from punt_lux.wire.stream.control_json import MAX_CONTROL_BYTES
from punt_lux.wire.stream.failure_code import FAILURE_CODES, FailureCode


class ReplyEnvelope(ControlFields):
    def failure(self) -> tuple[FailureCode, bool]:
        """Return a failure envelope's ``(code, retryable)``, or refuse the envelope.

        An older daemon names no code; its failure reads as a ``fault``, so a
        refused hello stays readable across a version upgrade.
        """
        keys = frozenset(self._raw)
        required = frozenset({"id", "ok", "error"})
        retryable = self._raw.get("retryable", False)
        if (
            keys - {"code", "retryable"} != required
            or self._raw.get("ok") is not False
            or type(retryable) is not bool
        ):
            raise ControlError("invalid failure envelope")
        return self._code(), retryable

    def _code(self) -> FailureCode:
        if "code" not in self._raw:
            return "fault"
        code = self._raw.get("code")
        for known in FAILURE_CODES:
            if code == known:
                return known
        raise ControlError("failure code is not one the protocol names")

    @staticmethod
    def encode(raw: Mapping[str, object]) -> bytes:
        data = json.dumps(dict(raw), ensure_ascii=False, allow_nan=False).encode()
        if not data or len(data) > MAX_CONTROL_BYTES:
            raise ControlError("reply exceeds control size limit")
        return data

    @staticmethod
    def decode(data: bytes) -> Mapping[str, object]:
        if not data or len(data) > MAX_CONTROL_BYTES:
            raise ControlError("reply exceeds control size limit")
        try:
            raw: object = json.loads(
                data.decode("utf-8"),
                object_pairs_hook=ReplyEnvelope._object,
                parse_constant=ReplyEnvelope._reject_constant,
            )
        except (UnicodeError, ValueError) as error:
            raise ControlError("invalid reply JSON") from error
        if not isinstance(raw, dict):
            raise ControlError("reply must be an object")
        return cast("dict[str, object]", raw)

    @staticmethod
    def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ControlError(f"duplicate reply field {key}")
            result[key] = value
        return result

    @staticmethod
    def _reject_constant(value: str) -> object:
        raise ControlError(f"non-finite reply value {value}")

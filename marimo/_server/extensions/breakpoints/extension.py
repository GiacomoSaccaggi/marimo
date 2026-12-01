# Copyright 2026 Marimo. All rights reserved.
"""Breakpoint requests for the notebook's attached runtime."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from marimo._core import protocol
from marimo._core.errors import Conflict, Invalid, NoRuntime
from marimo._core.result import Ok
from marimo._core.stream import utcnow
from marimo._runtime.commands import SetBreakpointsCommand
from marimo._server.extensions.breakpoints import _generated as api
from marimo._types.ids import CellId_t

if TYPE_CHECKING:
    from collections.abc import Iterator

    from marimo._server.extensions.scope import NotebookScope
    from marimo._session.session import Session


class Breakpoints:
    def __init__(self, scope: NotebookScope) -> None:
        self._scope = scope
        self._record: api.Breakpoints | None = None
        self._session: Session | None = None

    @contextmanager
    def bind_session(
        self, runtime_id: protocol.RuntimeId, session: Session
    ) -> Iterator[None]:
        self._session = session
        self._record = api.Breakpoints(runtime_id=runtime_id, cells={})
        try:
            self._scope.publish(api.event(self._record, time=utcnow()))
            yield
        finally:
            self._record = None
            self._session = None

    def snapshot(self) -> api.Breakpoints | None:
        return self._record

    async def replace(
        self, call: api.Replace.Call, context: object
    ) -> api.Replace.Result:
        del context
        runtime = self._scope.notebook.live_runtime
        if runtime is None:
            raise NoRuntime("The notebook has no live runtime")
        if (
            self._record is None
            or self._session is None
            or not isinstance(runtime.state, protocol.RuntimeReady)
        ):
            raise Conflict("The runtime is not ready")
        if "" in call.body.cells:
            raise Invalid("A breakpoint cell id must be nonempty")
        cells = {
            cell: tuple(sorted(set(lines)))
            for cell, lines in call.body.cells.items()
            if lines
        }
        if cells != self._record.cells:
            self._session.put_control_request(
                SetBreakpointsCommand(
                    breakpoints={
                        CellId_t(cell): list(lines)
                        for cell, lines in cells.items()
                    }
                ),
                from_consumer_id=None,
            )
            self._record = api.Breakpoints(runtime_id=runtime.id, cells=cells)
            self._scope.publish(
                api.event(
                    self._record,
                    request_id=call.headers.idempotency_key,
                    time=utcnow(),
                )
            )
        return Ok(self._record)


@contextmanager
def open(scope: NotebookScope) -> Iterator[api.Handlers[object]]:  # noqa: A001
    state = Breakpoints(scope)
    with scope.on_session(state.bind_session):
        yield state

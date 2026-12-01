# Copyright 2026 Marimo. All rights reserved.
"""Extensions owned by one loaded editor notebook."""

from __future__ import annotations

from contextlib import ExitStack
from typing import TYPE_CHECKING, TypeVar

from marimo._core.stream import RoutedEvent
from marimo._server.extensions.breakpoints import (
    _generated as breakpoint_api,
    extension as breakpoints,
)
from marimo._server.extensions.scope import NotebookScope

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager

    from marimo._core.notebook import Notebook
    from marimo._core.stream import ExtensionEvent

_Handlers = TypeVar("_Handlers")


class NotebookExtensions:
    def __init__(self, notebook: Notebook) -> None:
        self.scope = NotebookScope(notebook)
        self._lifetime = ExitStack()
        self._snapshots: list[Callable[[], ExtensionEvent | None]] = []
        self.breakpoints = self.install(
            breakpoints.open, breakpoint_api.snapshot
        )

    def install(
        self,
        factory: Callable[[NotebookScope], AbstractContextManager[_Handlers]],
        snapshot: Callable[[_Handlers], ExtensionEvent | None],
    ) -> _Handlers:
        """Open an extension during notebook setup, before a session attaches."""
        handlers = self._lifetime.enter_context(factory(self.scope))
        self._snapshots.append(lambda: snapshot(handlers))
        return handlers

    def snapshot(self) -> Iterator[RoutedEvent]:
        for read in self._snapshots:
            if (event := read()) is not None:
                yield RoutedEvent(event, notebook_id=self.scope.notebook.id)

    def close(self) -> None:
        try:
            self.scope.detach()
        finally:
            self._snapshots.clear()
            self._lifetime.close()

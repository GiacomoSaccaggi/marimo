# Copyright 2026 Marimo. All rights reserved.
"""Resources owned by a loaded notebook and its successive sessions."""

from __future__ import annotations

from contextlib import AbstractContextManager, ExitStack, contextmanager
from typing import TYPE_CHECKING

from marimo._core.stream import RoutedEvent

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from marimo._core import protocol
    from marimo._core.notebook import Notebook
    from marimo._core.stream import ExtensionEvent
    from marimo._session.session import Session

    SessionBinding = Callable[
        [protocol.RuntimeId, Session], AbstractContextManager[None]
    ]


class NotebookScope:
    def __init__(self, notebook: Notebook) -> None:
        self.notebook = notebook
        self._bindings: list[SessionBinding] = []
        self._session = ExitStack()

    @contextmanager
    def on_session(self, bind: SessionBinding) -> Iterator[None]:
        """During extension setup, register work for each attached session."""
        self._bindings.append(bind)
        try:
            yield
        finally:
            self._bindings.remove(bind)

    def attach(self, runtime_id: protocol.RuntimeId, session: Session) -> None:
        self.detach()
        with ExitStack() as stack:
            for bind in self._bindings:
                stack.enter_context(bind(runtime_id, session))
            self._session = stack.pop_all()

    def detach(self) -> None:
        self._session.close()

    def publish(self, event: ExtensionEvent) -> None:
        self.notebook.sink.append(
            RoutedEvent(event, notebook_id=self.notebook.id)
        )

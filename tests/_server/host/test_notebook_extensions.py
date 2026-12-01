# Copyright 2026 Marimo. All rights reserved.
from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

import msgspec
import pytest

from marimo._core import protocol
from marimo._core.stream import ExtensionEvent
from marimo._server.host.bridge import SessionBridge
from tests._core.conftest import names
from tests._server.host.conftest import FakeSession
from tests._server.host.test_host_bridge import prepare

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from marimo._server.extensions.scope import NotebookScope
    from marimo._session.session import Session
    from tests._server.host.conftest import FakeManager


class RuntimeInfo(msgspec.Struct, frozen=True):
    runtime_id: protocol.RuntimeId


class RuntimeInfoEvent(ExtensionEvent, frozen=True, tag="marimo.runtime_info"):
    data: RuntimeInfo


@pytest.mark.parametrize("remove", [True, False], ids=["remove", "shutdown"])
async def test_a_notebook_extension_outlives_its_session(
    manager: FakeManager, tmp_path: Path, remove: bool
) -> None:
    prepare(manager, tmp_path, "a.py")
    bridge = SessionBridge(manager)  # type: ignore[arg-type]
    await bridge.open()
    (notebook,) = bridge.host.notebooks.values()
    notebook_id = notebook.id
    extensions = await bridge.extensions(notebook_id)
    lifetime: list[str] = []

    @contextmanager
    def runtime_info(
        scope: NotebookScope,
    ) -> Iterator[Callable[[], RuntimeInfoEvent | None]]:
        current: RuntimeInfoEvent | None = None

        @contextmanager
        def bind(
            runtime_id: protocol.RuntimeId, _session: Session
        ) -> Iterator[None]:
            nonlocal current
            current = RuntimeInfoEvent(RuntimeInfo(runtime_id))
            scope.publish(current)
            lifetime.append("attach")
            try:
                yield
            finally:
                current = None
                lifetime.append("detach")

        with scope.on_session(bind):
            lifetime.append("open")
            try:
                yield lambda: current
            finally:
                lifetime.append("close")

    read = extensions.install(runtime_info, lambda snapshot: snapshot())
    session = FakeSession(str(tmp_path / "a.py"))
    await bridge.bind(notebook_id, session)  # type: ignore[arg-type]
    first = read()
    assert first is not None
    reset = bridge.initial_events(
        "expired", {"marimo.runtime_info"}, notebook_id=notebook_id
    )
    assert names(reset) == ["reset", "marimo.runtime_info", "ready"]
    assert reset[1].event == first
    session.close()
    assert read() is None

    replacement = FakeSession(str(tmp_path / "a.py"))
    await bridge.bind(notebook_id, replacement)  # type: ignore[arg-type]
    second = read()
    assert second is not None
    assert second != first
    if remove:
        bridge.index.forget(notebook_id)
    bridge.close()
    assert lifetime == [
        "open",
        "attach",
        "detach",
        "attach",
        "detach",
        "close",
    ]

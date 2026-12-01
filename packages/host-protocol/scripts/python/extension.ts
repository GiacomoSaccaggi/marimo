/* Copyright 2026 Marimo. All rights reserved. */

/** Python bindings owned by one marimo notebook extension. */
import { HttpApi, OpenApi } from "effect/http-api";
import { referencePolicy } from "../../src/Host.ts";
import { makeHostContract } from "../../src/contract.ts";
import { features } from "../../src/experimental/index.ts";
import type { Feature } from "../../src/experimental/defineFeature.ts";
import { operation, operations } from "./calls.ts";
import { carried } from "./events.ts";
import { modelDefinitions } from "./models.ts";

export type NotebookExtension = Feature & { readonly name: `marimo.${string}` };

export function extensionModule(
  extension: NotebookExtension,
  portable: ReadonlySet<string>,
  command: string,
) {
  const { Api } = makeHostContract([...features, extension]);
  const doc = OpenApi.fromApi(Api, { referencePolicy });
  const record = carried(doc).records.find((r) => r.field === extension.name);
  if (!record) {
    throw new Error(`Missing retained record for ${extension.name}`);
  }
  const schemas = Object.fromEntries(
    Object.entries(doc.components.schemas).filter(
      ([name]) => !portable.has(name) && name !== record.event,
    ),
  );
  const { body } = modelDefinitions({ components: { schemas } });
  const endpoints = operations(
    (visit) => HttpApi.reflect(Api, visit),
    new Set(Object.keys(schemas)),
  )
    .flatMap(({ operations }) => operations)
    .filter((op) => op.path.startsWith(`/extensions/${extension.name}/`))
    .map((op) => {
      const prefix = `notebook.extensions.${extension.name.slice("marimo.".length)}.`;
      const name = op.id.slice(prefix.length);
      if (!op.id.startsWith(prefix) || !/^[a-z][a-z0-9_]*$/.test(name)) {
        throw new Error(
          `Expected an extension operation under ${prefix}: ${op.id}`,
        );
      }
      return {
        ...op,
        handler: name,
        name: name[0].toUpperCase() + name.slice(1),
      };
    });
  const names = endpoints.map((op) => op.name);
  const methods = endpoints.map(
    (op) =>
      `    async def ${op.handler}(self, call: ${op.name}.Call, context: _Context_contra, /) -> ${op.name}.Result: ...`,
  );
  const cases = endpoints.map((op) => {
    const handle =
      op.status === undefined
        ? `            return await handlers.${op.handler}(call, context)`
        : `            outcome = await handlers.${op.handler}(call, context)\n            if outcome.ok:\n                return result.Ok((${op.status}, outcome.value))\n            return outcome`;
    return `        case ${op.name}.Call():\n${handle}`;
  });
  const source = `${body}


class ${record.event}(ExtensionEvent, frozen=True, tag="${record.field}"):
    data: ${record.message}


def event(record: ${record.body}, *, request_id: str | UnsetType = UNSET, time: datetime | UnsetType = UNSET) -> ${record.event}:
    return ${record.event}(${record.message}(${record.field.replaceAll(".", "_")}=record, request_id=request_id, time=time))


${endpoints.map((op) => operation(op, op.name)).join("\n\n")}
_Context_contra = TypeVar("_Context_contra", contravariant=True)


class Handlers(Protocol[_Context_contra]):
    def snapshot(self) -> ${record.body} | None: ...

${methods.join("\n\n")}


def snapshot(handlers: Handlers[_Context_contra]) -> ${record.event} | None:
    record = handlers.snapshot()
    return None if record is None else event(record)


OPERATIONS = (${names.join(", ")},)
Call: TypeAlias = ${names.map((name) => `${name}.Call`).join(" | ")}


async def handle(handlers: Handlers[_Context_contra], call: Call, context: _Context_contra) -> protocol.api.Result:
    match call:
${cases.join("\n")}
    assert_never(call)
`;
  const uses = (name: string) =>
    new RegExp(`(?<![.\\w])${name}\\b`).test(source);
  const imports = (module: string, candidates: ReadonlyArray<string>) => {
    const needed = candidates.filter(uses);
    return needed.length ? [`from ${module} import ${needed.join(", ")}`] : [];
  };
  return `# Copyright 2026 Marimo. All rights reserved.
# AUTO-GENERATED FILE — DO NOT EDIT.
# Regenerate with \`${command}\`.
# ruff: noqa: TC003 - msgspec resolves annotations at runtime
from __future__ import annotations

from datetime import datetime
${imports("typing", ["TYPE_CHECKING", "Annotated", "Any", "Final", "Literal", "NewType", "Protocol", "TypeAlias", "TypeVar", "assert_never"]).join("\n")}

import msgspec
${imports("msgspec", ["UNSET", "Meta", "Struct", "UnsetType"]).join("\n")}

from marimo._core import protocol, result
${[...imports("marimo._core.protocol", [...portable].toSorted()), ...imports("marimo._core.protocol.api", ["CommonProblem", "MutationProblem"])].join("\n")}
from marimo._core.stream import ExtensionEvent

${source}`;
}

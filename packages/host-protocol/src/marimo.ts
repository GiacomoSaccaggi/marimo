/* Copyright 2026 Marimo. All rights reserved. */

import { makeHostContract } from "./contract.ts";
import * as Experimental from "./experimental/index.ts";
import breakpoints from "./marimo/breakpoints.ts";

export { defineNotebookExtension } from "./marimo/defineNotebookExtension.ts";
export const extensions = [breakpoints] as const;
export const features = [...Experimental.features, ...extensions] as const;
export const { Api, events } = makeHostContract(features);

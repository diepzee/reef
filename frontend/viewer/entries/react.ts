import * as React from "react";
import * as ReactDOM from "react-dom";
import * as ReactDOMClient from "react-dom/client";
import * as ReactJsxRuntime from "react/jsx-runtime";

const libs = ((window as unknown as { __reefLibs?: Record<string, unknown> }).__reefLibs ??= {});

libs["react"] = { __esModule: true, ...React, default: React };
libs["react/jsx-runtime"] = { __esModule: true, ...ReactJsxRuntime, default: ReactJsxRuntime };
libs["react/jsx-dev-runtime"] = { __esModule: true, ...ReactJsxRuntime, default: ReactJsxRuntime };
libs["react-dom"] = { __esModule: true, ...ReactDOM, default: ReactDOM };
libs["react-dom/client"] = { __esModule: true, ...ReactDOMClient, default: ReactDOMClient };

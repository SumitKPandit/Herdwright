// A sandboxed preload runs as CommonJS, so electron is loaded with require.
const { contextBridge } = require("electron") as typeof import("electron");

contextBridge.exposeInMainWorld("herdwright", {});

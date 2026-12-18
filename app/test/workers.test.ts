// Story 3: the Workers pane follows /workers.json.
import { test } from "node:test";
import assert from "node:assert/strict";
import { WorkersModel } from "../src/renderer/workers.ts";
import type { Worker } from "../src/shared/types.ts";

const s1: Worker = { session: "S1", task: "T1", title: "One", hat: "build", state: "running" };
const s2: Worker = { session: "S2", task: "T2", title: "Two", hat: "review", state: "waiting_user" };
const s3: Worker = { session: "S3", task: "T3", title: "Three", hat: "qa", state: "running" };

test("the list follows workers.json", () => {
  const model = new WorkersModel();
  assert.deepEqual(model.rows, []);
  model.update([s1, s2]);
  assert.deepEqual(
    model.rows.map((w) => w.session),
    ["S1", "S2"],
  );
  model.update([s2, s3]);
  assert.deepEqual(
    model.rows.map((w) => w.session),
    ["S2", "S3"],
  );
  model.update([{ ...s2, state: "running" }]);
  assert.deepEqual(model.rows, [{ ...s2, state: "running" }]);
});

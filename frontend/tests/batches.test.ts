import assert from "node:assert/strict";
import test from "node:test";
import { planBatches } from "../src/materials/batches.ts";

const limits = {
  max_files: 100,
  max_file_bytes: 25 * 1024 * 1024,
  max_request_bytes: 250 * 1024 * 1024,
  supported_extensions: [".txt", ".png", ".pptx"],
};

test("hundreds of selected files stay within count and byte limits", () => {
  const items = Array.from({ length: 350 }, (_, index) => ({
    key: String(index),
    file: new File([new Uint8Array(1024)], `${index}.png`),
  }));
  const plan = planBatches(items, limits);
  assert.equal(plan.rejected.length, 0);
  assert.deepEqual(plan.batches.map(batch => batch.length), [100, 100, 100, 50]);
  assert.equal(new Set(plan.batches.flat().map(item => item.key)).size, 350);
  const smaller = planBatches(items, { ...limits, max_request_bytes: 20000 });
  assert(smaller.batches.every(batch => 8192 + batch.reduce((total, item) => total + item.file.size + 1024 + new TextEncoder().encode(item.file.name).length, 0) <= 20000));
  assert.equal(smaller.batches.flat().length, 350);
});

test("rejected files do not prevent valid files entering a batch", () => {
  const files = [new File([], "empty.txt"), new File(["bad"], "bad.exe"), new File(["ok"], "good.txt"), new File([new Uint8Array(100)], "large.png")];
  const plan = planBatches(files.map((file, index) => ({key: String(index), file})), { ...limits, max_file_bytes: 50 });
  assert.equal(plan.rejected.length, 3);
  assert.deepEqual(plan.batches.flat().map(item => item.file.name), ["good.txt"]);
});

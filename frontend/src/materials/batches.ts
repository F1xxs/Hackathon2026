import type { Limits } from "./api";

export type PendingFile = { key: string; file: File };
export type BatchPlan = {
  batches: PendingFile[][];
  rejected: { item: PendingFile; reason: string }[];
};

export function planBatches(items: PendingFile[], limits: Limits): BatchPlan {
  const batches: PendingFile[][] = [],
    rejected: BatchPlan["rejected"] = [];
  let batch: PendingFile[] = [],
    bytes = 8192;
  for (const item of items) {
    const suffix = `.${item.file.name.split(".").at(-1)?.toLowerCase()}`;
    const weight =
      item.file.size + new TextEncoder().encode(item.file.name).length + 1024;
    let reason = "";
    if (!limits.supported_extensions.includes(suffix))
      reason = "Unsupported file type.";
    else if (!item.file.size) reason = "Empty files cannot be uploaded.";
    else if (item.file.size > limits.max_file_bytes)
      reason = "File exceeds the server’s per-file size limit.";
    else if (weight + 8192 > limits.max_request_bytes)
      reason = "File cannot fit within the server’s request limit.";
    if (reason) {
      rejected.push({ item, reason });
      continue;
    }
    if (
      batch.length &&
      (batch.length >= limits.max_files ||
        bytes + weight > limits.max_request_bytes)
    ) {
      batches.push(batch);
      batch = [];
      bytes = 8192;
    }
    batch.push(item);
    bytes += weight;
  }
  if (batch.length) batches.push(batch);
  return { batches, rejected };
}

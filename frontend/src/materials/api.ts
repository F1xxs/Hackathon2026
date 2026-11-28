export type Section = {
  id: string;
  subject_id: string;
  type: "lecture" | "week" | "part";
  number: number | null;
  title: string;
  sort_order: number;
};
export type Material = {
  id: string;
  subject_id: string;
  section_id: string | null;
  filename: string | null;
  title: string;
  kind: "file" | "link";
  status: "queued" | "processing" | "ready" | "failed";
  error: string | null;
  size_bytes: number;
  url: string | null;
};
export type UploadResult = {
  filename: string;
  document: Material | null;
  duplicate: boolean;
  section_conflict: boolean;
  error: string | null;
};
export type Limits = {
  max_files: number;
  max_file_bytes: number;
  max_request_bytes: number;
  supported_extensions: string[];
};
export type Subject = { id: string; name: string };
export type Session = {
  user: { display_name: string; role: "student" | "teacher" };
  session: { csrf_token: string };
};
export type Analysis = {
  id: string;
  kind: string;
  position: number;
  source_text: string;
  extracted_text: string;
  visual_description: string;
  uncertainty: string;
  status: string;
  error: string | null;
  teacher_notes?: string;
  image_url: string | null;
};
export type Hit = {
  title: string;
  filename: string | null;
  section: Section | null;
  chunk: { text: string; page: number | null; slide: number | null };
  image_url: string | null;
};

export async function api<T>(
  path: string,
  csrf: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  if (csrf) headers.set("X-CSRF-Token", csrf);
  if (options.body && !(options.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const response = await fetch(`/api${path}`, {
    ...options,
    headers,
    credentials: "same-origin",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      body.error?.message ??
        body.detail ??
        `Request failed (${response.status})`,
    );
  }
  return response.status === 204
    ? (undefined as T)
    : (response.json() as Promise<T>);
}

export async function allMaterials(
  subject: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<Material[]> {
  const result: Material[] = [];
  let cursor: string | null = null;
  do {
    const page: { items: Material[]; next_cursor: string | null } = await api(
      `/subjects/${encodeURIComponent(subject)}/materials?limit=100${cursor ? `&cursor=${cursor}` : ""}`,
      csrf,
      { signal },
    );
    result.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return result;
}

export function sectionName(section: Section): string {
  return `${section.type[0].toUpperCase()}${section.type.slice(1)}${section.number === null ? "" : ` ${section.number}`}: ${section.title}`;
}

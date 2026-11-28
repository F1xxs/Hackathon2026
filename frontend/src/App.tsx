import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, allMaterials, sectionName } from "./materials/api";
import type {
  Analysis,
  Hit,
  Limits,
  Material,
  Section,
  Session,
  Subject,
  UploadResult,
} from "./materials/api";
import { planBatches } from "./materials/batches";
import { Modal } from "./materials/Modal";
import "./App.css";

type UploadRow = {
  key: string;
  name: string;
  material?: Material;
  error?: string;
  notice?: string;
  uploading?: boolean;
};
const path = (subject: string) => `/subjects/${encodeURIComponent(subject)}`;

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [checking, setChecking] = useState(true);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subject, setSubject] = useState("");
  const [sections, setSections] = useState<Section[]>([]);
  const [section, setSection] = useState("");
  const [materials, setMaterials] = useState<Material[]>([]);
  const [limits, setLimits] = useState<Limits | null>(null);
  const [uploads, setUploads] = useState<UploadRow[]>([]);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Section | "new" | null>(null);
  const [preview, setPreview] = useState<{
    material: Material;
    items: Analysis[];
  } | null>(null);
  const [hits, setHits] = useState<Hit[] | null>(null);
  const csrf = session?.session.csrf_token ?? "";

  useEffect(() => {
    const controller = new AbortController();
    api<Session>("/auth/me", "", { signal: controller.signal })
      .then(setSession)
      .catch(() => {})
      .finally(() => setChecking(false));
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    api<{ items: Subject[] }>("/subjects?limit=100", csrf, {
      signal: controller.signal,
    })
      .then((data) => setSubjects(data.items))
      .catch(() => {});
    return () => controller.abort();
  }, [session, csrf]);
  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      if (!subject) return;
      const [newSections, newLimits, newMaterials] = await Promise.all([
        api<Section[]>(`${path(subject)}/sections`, csrf, { signal }),
        api<Limits>(`${path(subject)}/materials/limits`, csrf, { signal }),
        allMaterials(subject, csrf, signal),
      ]);
      if (!signal?.aborted) {
        setSections(newSections);
        setLimits(newLimits);
        setMaterials(newMaterials);
      }
    },
    [subject, csrf],
  );
  useEffect(() => {
    if (!subject) return;
    const controller = new AbortController();
    let running = false;
    async function poll() {
      if (running) return;
      running = true;
      try {
        await refresh(controller.signal);
      } catch (reason) {
        if (!controller.signal.aborted) setError(String(reason));
      } finally {
        running = false;
      }
    }
    void poll();
    const timer = window.setInterval(() => {
      void poll();
    }, 3000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [subject, refresh]);

  async function action(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await work();
      await refresh();
    } catch (reason) {
      setError(String(reason));
    } finally {
      setBusy(false);
    }
  }
  function chooseSubject(value: string) {
    setSubject(value);
    setSection("");
    setMaterials([]);
    setLimits(null);
    setUploads([]);
    setHits(null);
    setPreview(null);
    setEditing(null);
    setError("");
  }
  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await action(async () =>
      setSession(
        await api<Session>("/auth/login", "", {
          method: "POST",
          body: JSON.stringify({
            email: data.get("email"),
            password: data.get("password"),
          }),
        }),
      ),
    );
  }
  async function upload(files: File[]) {
    if (!limits || !subject || uploading) return;
    const items = files.map((file) => ({ key: crypto.randomUUID(), file }));
    const plan = planBatches(items, limits);
    setUploads(
      items.map((item) => ({
        key: item.key,
        name: item.file.name,
        uploading: true,
      })),
    );
    for (const rejected of plan.rejected)
      setUploads((old) =>
        old.map((row) =>
          row.key === rejected.item.key
            ? { ...row, uploading: false, error: rejected.reason }
            : row,
        ),
      );
    setUploading(true);
    try {
      for (const batch of plan.batches) {
        const form = new FormData();
        if (section) form.append("section_id", section);
        batch.forEach((item) => form.append("files", item.file));
        try {
          const data = await api<{ results: UploadResult[] }>(
            `${path(subject)}/materials`,
            csrf,
            { method: "POST", body: form },
          );
          setUploads((old) =>
            old.map((row) => {
              const index = batch.findIndex((item) => item.key === row.key);
              if (index < 0) return row;
              const result = data.results[index];
              return {
                ...row,
                uploading: false,
                material: result?.document ?? undefined,
                error: result
                  ? (result.error ?? undefined)
                  : "No result returned. Refresh the library or retry this file.",
                notice: result?.duplicate
                  ? result.section_conflict
                    ? "Already uploaded in another section. Its original section was kept."
                    : "Already uploaded. Existing material kept."
                  : undefined,
              };
            }),
          );
        } catch (reason) {
          setUploads((old) =>
            old.map((row) =>
              batch.some((item) => item.key === row.key)
                ? { ...row, uploading: false, error: String(reason) }
                : row,
            ),
          );
        }
      }
      await refresh();
    } catch (reason) {
      setError(String(reason));
    } finally {
      setUploading(false);
    }
  }
  async function saveSection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const body = {
      type: data.get("type"),
      number: data.get("number") === "" ? null : Number(data.get("number")),
      title: data.get("title"),
      sort_order:
        editing && editing !== "new" ? editing.sort_order : sections.length,
    };
    await action(async () => {
      await api(
        `${path(subject)}/sections${editing === "new" ? "" : `/${(editing as Section).id}`}`,
        csrf,
        {
          method: editing === "new" ? "POST" : "PATCH",
          body: JSON.stringify(body),
        },
      );
      setEditing(null);
    });
  }
  const visible = materials.filter((material) =>
    section ? material.section_id === section : !material.section_id,
  );
  const uploadedIds = new Set(uploads.map((row) => row.material?.id));
  const rows: UploadRow[] = [
    ...uploads.map((row) => ({
      ...row,
      material:
        materials.find((item) => item.id === row.material?.id) ?? row.material,
    })),
    ...visible
      .filter((item) => !uploadedIds.has(item.id))
      .map((material) => ({
        key: material.id,
        name: material.filename ?? material.title,
        material,
      })),
  ];

  if (checking)
    return (
      <main className="loading" role="status">
        Opening course library…
      </main>
    );
  if (!session)
    return (
      <main className="login">
        <h1>Course library</h1>
        <p>Organize the material your students learn from.</p>
        <form onSubmit={login}>
          <label>
            Email
            <input name="email" type="email" autoComplete="username" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button disabled={busy}>Sign in</button>
        </form>
      </main>
    );
  return (
    <div className="library">
      <a className="skip-link" href="#main-content">
        Skip to materials
      </a>
      <header>
        <a href="/" className="brand">
          Course library
        </a>
        <span>{session.user.display_name}</span>
        <button
          className="quiet"
          disabled={uploading}
          onClick={() =>
            void action(async () => {
              await api("/auth/logout", csrf, { method: "POST" });
              setSession(null);
              chooseSubject("");
            })
          }
        >
          Sign out
        </button>
      </header>
      {session.user.role !== "teacher" ? (
        <main className="content">
          <h1>Student account</h1>
          <p>
            This workspace manages teaching materials. Sign in with a teacher
            account to manage materials for your subjects.
          </p>
        </main>
      ) : (
        <div className="workspace">
          <aside aria-label="Subjects and sections">
            <label>
              Subject
              <select
                value={subject}
                disabled={uploading}
                onChange={(event) => chooseSubject(event.target.value)}
              >
                <option value="">Choose a subject</option>
                {subjects.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            {subject && (
              <>
                <div className="section-heading">
                  <h2>Sections</h2>
                  <button
                    className="quiet"
                    disabled={busy || uploading}
                    onClick={() => setEditing("new")}
                  >
                    Add
                  </button>
                </div>
                <button
                  className={`section-button ${!section ? "selected" : ""}`}
                  disabled={uploading}
                  onClick={() => {
                    setSection("");
                    setHits(null);
                  }}
                >
                  Unassigned
                </button>
                {sections.map((item, index) => (
                  <div className="section-row" key={item.id}>
                    <button
                      className={`section-button ${section === item.id ? "selected" : ""}`}
                      disabled={uploading}
                      onClick={() => {
                        setSection(item.id);
                        setHits(null);
                      }}
                    >
                      {sectionName(item)}
                    </button>
                    <button
                      className="quiet"
                      aria-label={`Edit ${item.title}`}
                      disabled={busy || uploading}
                      onClick={() => setEditing(item)}
                    >
                      Edit
                    </button>
                    {index > 0 && (
                      <button
                        className="quiet"
                        aria-label={`Move ${item.title} up`}
                        disabled={busy || uploading}
                        onClick={() =>
                          void action(async () => {
                            const order = sections.map((value) => value.id);
                            [order[index - 1], order[index]] = [
                              order[index],
                              order[index - 1],
                            ];
                            await api(`${path(subject)}/sections/order`, csrf, {
                              method: "PUT",
                              body: JSON.stringify({ section_ids: order }),
                            });
                          })
                        }
                      >
                        ↑
                      </button>
                    )}
                  </div>
                ))}
              </>
            )}
          </aside>
          <main id="main-content" className="content">
            <div className="page-heading">
              <div>
                <h1>
                  {subject
                    ? subjects.find((item) => item.id === subject)?.name
                    : "Your teaching materials"}
                </h1>
                <p>
                  {subject
                    ? sections.find((item) => item.id === section)
                      ? sectionName(
                          sections.find((item) => item.id === section)!,
                        )
                      : "Unassigned materials"
                    : "Choose a subject before adding files or links."}
                </p>
              </div>
              {subject && <span>{materials.length} materials</span>}
            </div>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            {subject && (
              <>
                <section className="intake">
                  <h2>Add course material</h2>
                  <p>
                    Images, presentations, PDFs and text. Large selections are
                    split into batches automatically.
                  </p>
                  <label className="upload-picker">
                    Choose files
                    <input
                      aria-label="Choose files to upload"
                      type="file"
                      multiple
                      accept={limits?.supported_extensions.join(",")}
                      disabled={!limits || uploading}
                      onChange={(event) => {
                        void upload(Array.from(event.target.files ?? []));
                        event.currentTarget.value = "";
                      }}
                    />
                  </label>
                  {uploading && (
                    <p role="status">
                      Uploading batches. Follow each file below.
                    </p>
                  )}
                  <form
                    className="link-form"
                    onSubmit={(event) => {
                      event.preventDefault();
                      const form = event.currentTarget;
                      const data = new FormData(form);
                      void action(async () => {
                        const results = await api<
                          { duplicate: boolean; section_conflict: boolean }[]
                        >(`${path(subject)}/materials/links`, csrf, {
                          method: "POST",
                          body: JSON.stringify({
                            section_id: section || null,
                            links: [
                              {
                                url: data.get("url"),
                                title: data.get("title"),
                                description: data.get("description"),
                              },
                            ],
                          }),
                        });
                        if (results.some((item) => item.section_conflict))
                          setError(
                            "This link already exists in a different section. Its section was kept.",
                          );
                        form.reset();
                      });
                    }}
                  >
                    <label>
                      Link URL
                      <input
                        name="url"
                        type="url"
                        placeholder="https://…"
                        required
                      />
                    </label>
                    <label>
                      Title
                      <input name="title" required maxLength={500} />
                    </label>
                    <label>
                      Description
                      <input
                        name="description"
                        placeholder="What students can find here"
                      />
                    </label>
                    <button disabled={busy || uploading}>Save link</button>
                  </form>
                  <p className="hint">
                    Links save the URL and your description. Website contents
                    are not fetched.
                  </p>
                </section>
                <form
                  className="search-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const data = new FormData(event.currentTarget);
                    void action(async () =>
                      setHits(
                        (
                          await api<{ hits: Hit[] }>(
                            `${path(subject)}/materials/search`,
                            csrf,
                            {
                              method: "POST",
                              body: JSON.stringify({
                                query: data.get("query"),
                                section_id: section || null,
                                unassigned: !section,
                              }),
                            },
                          )
                        ).hits,
                      ),
                    );
                  }}
                >
                  <label>
                    Search this section
                    <input
                      name="query"
                      type="search"
                      required
                      placeholder="Ask about a topic or diagram…"
                    />
                  </label>
                  <button disabled={busy}>Search</button>
                  {hits && (
                    <button
                      type="button"
                      className="quiet"
                      onClick={() => setHits(null)}
                    >
                      Clear
                    </button>
                  )}
                </form>
                {hits && (
                  <section aria-label="Search results">
                    {!hits.length && <p>No matching passages found.</p>}
                    {hits.map((hit, index) => (
                      <article className="search-hit" key={index}>
                        <h3>{hit.filename ?? hit.title}</h3>
                        <p className="hint">
                          {hit.section
                            ? sectionName(hit.section)
                            : "Unassigned"}
                          {hit.chunk.slide
                            ? ` / Slide ${hit.chunk.slide}`
                            : hit.chunk.page
                              ? ` / Page ${hit.chunk.page}`
                              : ""}
                        </p>
                        <p className="source-text">{hit.chunk.text}</p>
                      </article>
                    ))}
                  </section>
                )}
                <section>
                  <h2>Materials</h2>
                  <p className="visually-hidden" aria-live="polite">
                    {uploading
                      ? "Uploading files"
                      : `${materials.filter((item) => item.status === "ready").length} ready, ${materials.filter((item) => item.status === "failed").length} failed, ${materials.filter((item) => ["queued", "processing"].includes(item.status)).length} pending`}
                  </p>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Name</th>
                          <th>Status</th>
                          <th>Section</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((row) => (
                          <tr key={row.key}>
                            <td>
                              <strong>{row.name}</strong>
                              {row.notice && (
                                <p className="hint">{row.notice}</p>
                              )}
                              {(row.error || row.material?.error) && (
                                <p className="error">
                                  {row.error || row.material?.error}
                                </p>
                              )}
                            </td>
                            <td>
                              <span
                                className={`status ${row.error ? "failed" : row.uploading ? "uploading" : row.material?.status}`}
                              >
                                {row.error
                                  ? "failed"
                                  : row.uploading
                                    ? "uploading"
                                    : row.material?.status}
                              </span>
                            </td>
                            <td>
                              {row.material && (
                                <select
                                  aria-label={`Move ${row.name} to section`}
                                  value={row.material.section_id ?? ""}
                                  disabled={busy}
                                  onChange={(event) => {
                                    const id = event.target.value;
                                    void action(() =>
                                      api(
                                        `${path(subject)}/materials/${row.material!.id}`,
                                        csrf,
                                        {
                                          method: "PATCH",
                                          body: JSON.stringify({
                                            section_id: id || null,
                                          }),
                                        },
                                      ),
                                    );
                                  }}
                                >
                                  <option value="">Unassigned</option>
                                  {sections.map((item) => (
                                    <option key={item.id} value={item.id}>
                                      {sectionName(item)}
                                    </option>
                                  ))}
                                </select>
                              )}
                            </td>
                            <td>
                              <div className="actions">
                                {row.material?.kind === "file" && (
                                  <>
                                    <a
                                      href={`/api${path(subject)}/materials/${row.material.id}/download`}
                                    >
                                      Download
                                    </a>
                                    <button
                                      className="quiet"
                                      onClick={() =>
                                        void action(async () =>
                                          setPreview({
                                            material: row.material!,
                                            items: await api<Analysis[]>(
                                              `${path(subject)}/materials/${row.material!.id}/analysis`,
                                              csrf,
                                            ),
                                          }),
                                        )
                                      }
                                    >
                                      Inspect
                                    </button>
                                  </>
                                )}
                                {row.material?.kind === "link" && (
                                  <a
                                    href={row.material.url ?? undefined}
                                    target="_blank"
                                    rel="noreferrer"
                                  >
                                    Open link
                                  </a>
                                )}
                                {row.material?.status === "failed" && (
                                  <button
                                    className="quiet"
                                    disabled={busy}
                                    onClick={() =>
                                      void action(() =>
                                        api(
                                          `${path(subject)}/materials/${row.material!.id}/retry`,
                                          csrf,
                                          { method: "POST" },
                                        ),
                                      )
                                    }
                                  >
                                    Retry
                                  </button>
                                )}
                                {row.material && (
                                  <button
                                    className="quiet danger"
                                    disabled={
                                      busy ||
                                      row.material.status === "processing"
                                    }
                                    onClick={() => {
                                      if (window.confirm(`Delete ${row.name}?`))
                                        void action(() =>
                                          api(
                                            `${path(subject)}/materials/${row.material!.id}`,
                                            csrf,
                                            { method: "DELETE" },
                                          ),
                                        );
                                    }}
                                  >
                                    Delete
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {!rows.length && (
                    <p className="empty">
                      No materials here. Choose files or save a link above.
                    </p>
                  )}
                </section>
              </>
            )}
          </main>
        </div>
      )}
      {editing && (
        <Modal label="Edit section" onClose={() => setEditing(null)}>
          <h2 id="section-title">
            {editing === "new" ? "Create section" : "Edit section"}
          </h2>
          <form onSubmit={saveSection}>
            <label>
              Type
              <select
                name="type"
                defaultValue={editing === "new" ? "lecture" : editing.type}
              >
                <option value="lecture">Lecture</option>
                <option value="week">Week</option>
                <option value="part">Part</option>
              </select>
            </label>
            <label>
              Number (optional)
              <input
                name="number"
                type="number"
                min={0}
                defaultValue={editing === "new" ? "" : (editing.number ?? "")}
              />
            </label>
            <label>
              Title
              <input
                name="title"
                required
                maxLength={200}
                defaultValue={editing === "new" ? "" : editing.title}
                autoFocus
              />
            </label>
            <div className="actions">
              <button disabled={busy}>Save section</button>
              <button
                type="button"
                className="quiet"
                onClick={() => setEditing(null)}
              >
                Cancel
              </button>
              {editing !== "new" && (
                <button
                  type="button"
                  className="quiet danger"
                  disabled={busy}
                  onClick={() => {
                    const id = editing.id;
                    void action(async () => {
                      await api(`${path(subject)}/sections/${id}`, csrf, {
                        method: "DELETE",
                      });
                      setEditing(null);
                      setSection("");
                    });
                  }}
                >
                  Delete section
                </button>
              )}
            </div>
            <p className="hint">
              Deleting a section moves its materials to Unassigned.
            </p>
          </form>
        </Modal>
      )}
      {preview && (
        <Modal label="Material analysis" wide onClose={() => setPreview(null)}>
          <div className="section-heading">
            <h2 id="preview-title">{preview.material.filename}</h2>
            <button
              autoFocus
              className="quiet"
              onClick={() => setPreview(null)}
            >
              Close
            </button>
          </div>
          {!preview.items.length && (
            <p>This text document has no visual analysis records.</p>
          )}
          {preview.items.map((item) => (
            <article key={item.id}>
              <h3>
                {item.kind} {item.position}: {item.status}
              </h3>
              {item.image_url && (
                <img
                  loading="lazy"
                  width={960}
                  height={540}
                  src={item.image_url}
                  alt={`Rendered ${item.kind} ${item.position}`}
                />
              )}
              <h4>Source text</h4>
              <p className="source-text">
                {item.source_text || "No native text."}
              </p>
              <h4>Image transcription</h4>
              <p className="source-text">
                {item.extracted_text || "No image transcription."}
              </p>
              <h4>AI visual description</h4>
              <p>{item.visual_description || "No visual description."}</p>
              {item.uncertainty && (
                <p className="error">Uncertainty: {item.uncertainty}</p>
              )}
              {item.teacher_notes && (
                <>
                  <h4>Speaker notes (teacher only)</h4>
                  <p className="source-text">{item.teacher_notes}</p>
                </>
              )}
              {item.error && <p className="error">{item.error}</p>}
            </article>
          ))}
        </Modal>
      )}
    </div>
  );
}

import type { Project } from '../api/types'

export default function ProjectSelector({ projects, selected, pending, onChange }: {
  projects: Project[]; selected: string; pending: boolean; onChange: (id: string) => void
}) {
  const disconnected = !!selected && !projects.some(project => project.id === selected && project.connected)
  return <div className="project-selector">
    <label htmlFor="project">Local project</label>
    <select id="project" value={selected} disabled={pending} onChange={event => onChange(event.target.value)}>
      <option value="">No project attached</option>
      {disconnected && !projects.some(project => project.id === selected) && <option value={selected}>Project disconnected</option>}
      {projects.map(project => <option key={project.id} value={project.id}>{project.name}{project.connected ? '' : ' (offline)'} · {project.id.slice(0, 8)}</option>)}
    </select>
    <small>{disconnected ? 'You can keep chatting. Restart the CLI for this project to restore file access in this chat.' : projects.length ? 'Read-only access. Changing projects starts a new chat.' : 'Run make connect in the backend directory to connect a project.'}</small>
  </div>
}

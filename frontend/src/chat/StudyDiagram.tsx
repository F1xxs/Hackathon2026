type Step = { label: string; detail: string }

function parseDiagram(content: string): { title: string; steps: Step[] } | null {
  if (content.length > 6000) return null
  try {
    const value: unknown = JSON.parse(content)
    if (!value || typeof value !== 'object' || !('title' in value) || !('steps' in value)) return null
    if (typeof value.title !== 'string' || value.title.length > 160 || !Array.isArray(value.steps) || value.steps.length < 2 || value.steps.length > 8) return null
    const steps: Step[] = []
    for (const step of value.steps) {
      if (!step || typeof step.label !== 'string' || typeof step.detail !== 'string' || step.label.length > 100 || step.detail.length > 300) return null
      steps.push({ label: step.label, detail: step.detail })
    }
    return { title: value.title, steps }
  } catch { return null }
}

export default function StudyDiagram({ content }: { content: string }) {
  const diagram = parseDiagram(content)
  if (!diagram) return <p className="study-visual-unavailable">The diagram could not be displayed. Refer to the accompanying explanation.</p>
  return <figure className="study-diagram">
    <figcaption><strong>{diagram.title}</strong><span>Generated explanation diagram</span></figcaption>
    <ol>{diagram.steps.map((step, index) => <li key={index}><strong>{step.label}</strong><span>{step.detail}</span></li>)}</ol>
  </figure>
}

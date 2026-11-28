import Markdown from 'react-markdown'
import type { Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './markdown.css'

const plugins = [remarkGfm]
const components: Components = {
  // Chat titles use h1; reply headings sit below that level.
  h1: ({ children, id }) => <h2 id={id}>{children}</h2>,
  h2: ({ children, id }) => <h3 id={id}>{children}</h3>,
  h3: ({ children, id }) => <h4 id={id}>{children}</h4>,
  h4: ({ children, id }) => <h5 id={id}>{children}</h5>,
  h5: ({ children, id }) => <h6 id={id}>{children}</h6>,
  h6: ({ children, id }) => <h6 id={id}>{children}</h6>,
  a: ({ href, children, title, id }) => <a href={href} title={title} id={id} target="_blank" rel="noopener noreferrer">{children}</a>,
  pre: ({ children }) => <pre tabIndex={0} aria-label="Code block">{children}</pre>,
  table: ({ children }) => <div className="markdown-table" role="region" aria-label="Table" tabIndex={0}><table>{children}</table></div>,
}

export default function MarkdownContent({ children }: { children: string }) {
  // Keep raw HTML disabled and react-markdown's default safe URL handling.
  return <div className="markdown-content"><Markdown remarkPlugins={plugins} components={components}>{children}</Markdown></div>
}

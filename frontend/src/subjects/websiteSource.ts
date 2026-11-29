export type WebsiteImage = {
  source_url: string
  alt: string
  caption: string
  heading: string
  context: string
  media_type: string
  data_base64: string
}

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]!)

/** Embed the reviewed snapshot so images and their original context travel together. */
export function websiteSourceFile(title: string, url: string, content: string, images: WebsiteImage[] = []): File {
  const filename = title.replace(/[^\p{L}\p{N} _-]/gu, '').slice(0, 100) || 'Website source'
  const figures = images.map(image => `<figure><img src="data:${escapeHtml(image.media_type)};base64,${escapeHtml(image.data_base64)}" alt="${escapeHtml(image.alt)}"><figcaption>${escapeHtml([
    image.heading && `Section: ${image.heading}`,
    image.caption && `Caption: ${image.caption}`,
    image.alt && `Image description: ${image.alt}`,
    image.context && `Nearby text: ${image.context}`,
    `Original image URL: ${image.source_url}`,
    `Source page URL: ${url}`,
  ].filter(Boolean).join('\n'))}</figcaption></figure>`).join('\n')
  const html = `<!doctype html><html><head><meta charset="utf-8"><title>${escapeHtml(title)}</title></head><body><main><h1>${escapeHtml(title)}</h1><p>Source URL: ${escapeHtml(url)}</p><pre>${escapeHtml(content)}</pre>${figures}</main></body></html>`
  return new File([html], `${filename}.html`, { type: 'text/html' })
}

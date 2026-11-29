import type { Element, ElementContent, Root, Text } from 'hast'

/**
 * Rehype plugin for a "wave" entrance: every letter becomes its own span whose
 * CSS animation starts `msPerChar` after the previous letter. Letters of one
 * word share a non-wrapping span so words never break across lines.
 */
export function rehypeWave(msPerChar: number) {
  return () => (tree: Root) => {
    let index = 0

    const letter = (char: string): Element => ({
      type: 'element',
      tagName: 'span',
      properties: { className: ['wave-char'], style: `animation-delay: ${Math.round(index++ * msPerChar)}ms` },
      children: [{ type: 'text', value: char }],
    })

    const split = (text: Text): ElementContent[] =>
      text.value.split(/(\s+)/).filter(Boolean).map((part): ElementContent => {
        if (/^\s+$/.test(part)) {
          index += part.length
          return { type: 'text', value: part }
        }
        return {
          type: 'element',
          tagName: 'span',
          properties: { className: ['wave-word'] },
          children: Array.from(part).map(letter),
        }
      })

    const visit = (node: Root | Element) => {
      const next: Root['children'] = []
      for (const child of node.children) {
        if (child.type === 'text') next.push(...split(child))
        else {
          // Keep code/diagram payloads intact while prose animates.
          if (child.type === 'element' && child.tagName !== 'pre' && child.tagName !== 'code') visit(child)
          next.push(child)
        }
      }
      node.children = next as typeof node.children
    }

    visit(tree)
  }
}

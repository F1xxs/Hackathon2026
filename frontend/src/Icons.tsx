import upperFold from './assets/figma/af3e8.svg'
import lowerFold from './assets/figma/fa9cf.svg'
import book from './assets/figma/59f79.svg'
import bookCard from './assets/figma/f78e0.svg'
import bookActivity from './assets/figma/8ceca.svg'
import arrowRight from './assets/figma/155ed.svg'
import arrowCard from './assets/figma/78fe4.svg'
import file from './assets/figma/a1e97.svg'
import fileCard from './assets/figma/2ad22.svg'
import fileChoice from './assets/figma/d22a9.svg'
import fileSource from './assets/figma/4e1f2.svg'
import test from './assets/figma/b9155.svg'
import layers from './assets/figma/aacc4.svg'
import message from './assets/figma/2d090.svg'
import messageActive from './assets/figma/835df.svg'
import plus from './assets/figma/abbe3.svg'
import panel from './assets/figma/999a1.svg'
import search from './assets/figma/427d6.svg'
import leaf from './assets/figma/6c59d.svg'
import leafSmall from './assets/figma/3801b.svg'
import chevronDown from './assets/figma/2334c.svg'
import chevronRight from './assets/figma/a5fcd.svg'
import chevronChoice from './assets/figma/dcb30.svg'
import calculator from './assets/figma/800b3.svg'
import globe from './assets/figma/bbb86.svg'
import bookmark from './assets/figma/88fae.svg'
import arrowUp from './assets/figma/565d3.svg'

const icons = {
  book: [book, 16], bookCard: [bookCard, 19], bookActivity: [bookActivity, 22],
  arrowRight: [arrowRight, 16], arrowCard: [arrowCard, 19], arrowUp: [arrowUp, 17],
  file: [file, 16], fileCard: [fileCard, 15], fileChoice: [fileChoice, 18], fileSource: [fileSource, 14],
  test: [test, 22], layers: [layers, 22], message: [message, 15], messageActive: [messageActive, 15],
  plus: [plus, 17], panel: [panel, 18], search: [search, 16], leaf: [leaf, 15], leafSmall: [leafSmall, 14],
  chevronDown: [chevronDown, 14], chevronRight: [chevronRight, 12], chevronChoice: [chevronChoice, 16],
  calculator: [calculator, 15], globe: [globe, 15], bookmark: [bookmark, 18],
} as const

export type IconName = keyof typeof icons

export function Icon({ name }: { name: IconName }) {
  const [src, size] = icons[name]
  return <span className="icon" aria-hidden="true" style={{ width: size, height: size, maskImage: `url("${src}")` }} />
}

export function BrandMark() {
  return <span className="brand-mark" aria-hidden="true">
    <span className="upper-fold" style={{ width: 18.5504, height: 12.5, maskImage: `url("${upperFold}")` }} />
    <span className="lower-fold" style={{ width: 22.5, height: 16.6667, maskImage: `url("${lowerFold}")` }} />
  </span>
}

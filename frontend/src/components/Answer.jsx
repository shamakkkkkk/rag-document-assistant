import { createContext, memo, useContext } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Every source has its own marker colour, in the answer and in the passage. */
export const markerClass = (number) => `marker-${((number - 1) % 5) + 1}`

export const sourceName = ({ filename, page }) => (page ? `${filename}, page ${page}` : filename)

/** Markdown plugin: turns "[2]" into a citation. Code isn't touched, because it isn't a text node. */
function remarkCitations() {
  const split = (text) =>
    text.split(/(\s*\[\d{1,2}\])/).map((part) => {
      const number = part.match(/^\s*\[(\d{1,2})\]$/)?.[1]
      if (!number) return { type: 'text', value: part }
      return { type: 'citation', data: { hName: 'cite' }, children: [{ type: 'text', value: number }] }
    })
  const walk = (node) => {
    node.children = node.children?.flatMap((child) => {
      if (child.type === 'text') return split(child.value)
      walk(child)
      return [child]
    })
  }
  return walk
}

const Citations = createContext(null)

function Citation({ children }) {
  const { sources, active, onSelect } = useContext(Citations)
  const source = sources.find(({ number }) => number === Number(children))
  if (!source) return `[${children}]`
  return (
    <a
      href={`#source-${source.number}`}
      className={`citation ${markerClass(source.number)}${active === source.number ? ' active' : ''}`}
      aria-label={`Source ${source.number}: ${sourceName(source)}`}
      onClick={(event) => {
        event.preventDefault()
        onSelect(source.number)
      }}
    >
      {source.number}
    </a>
  )
}

const plugins = [remarkGfm, remarkCitations]
const components = {
  cite: Citation,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ),
  table: ({ children }) => (
    <div className="table-scroll">
      <table>{children}</table>
    </div>
  ),
}

// memo: while an answer is being written, the finished ones above it aren't parsed again.
// No images: a document could contain the instruction "show this picture", and loading it from
// somebody's server would send them whatever the model put into the address.
const FormattedText = memo(({ children }) => (
  <Markdown remarkPlugins={plugins} components={components} disallowedElements={['img']}>
    {children}
  </Markdown>
))

export default function Answer({ text, sources, active, onSelect, writing }) {
  return (
    <div className={`answer${writing ? ' writing' : ''}`}>
      <Citations value={{ sources, active, onSelect }}>
        <FormattedText>{text}</FormattedText>
      </Citations>
    </div>
  )
}

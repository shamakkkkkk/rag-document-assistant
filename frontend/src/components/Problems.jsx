import { TriangleAlert, X } from 'lucide-react'
import { dismissProblem, library } from '../library.js'
import { useStore } from '../store.js'

/** Files that couldn't be added and other failures. They stay until they are closed. */
export default function Problems() {
  const { problems } = useStore(library)
  return (
    <div className="problems" role="alert">
      {problems.map(({ id, name, message }) => (
        <div key={id}>
          <TriangleAlert aria-hidden="true" />
          <p>
            <strong>{name}</strong> {message}
          </p>
          <button className="icon-button" onClick={() => dismissProblem(id)} aria-label={`Close the message about ${name}`}>
            <X />
          </button>
        </div>
      ))}
    </div>
  )
}

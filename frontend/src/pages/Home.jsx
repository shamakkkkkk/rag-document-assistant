import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { startChat } from '../chats.js'
import Composer from '../components/Composer.jsx'
import DemoNotice from '../components/DemoNotice.jsx'
import MarkedPage from '../components/MarkedPage.jsx'
import Problems from '../components/Problems.jsx'
import Reading from '../components/Reading.jsx'
import UploadButton from '../components/UploadButton.jsx'
import { addSample, isSearchable, library } from '../library.js'
import { Link, navigate } from '../router.jsx'
import { useStore } from '../store.js'
import { count } from '../utils.js'

const open = (question, documentIds) => navigate(`/chat/${startChat(question, documentIds)}`)

function Welcome({ samples }) {
  const [adding, setAdding] = useState(null)

  async function add(sample) {
    setAdding(sample.id)
    await addSample(sample)
    setAdding(null)
  }

  return (
    <div className="welcome">
      <div className="welcome-text">
        <h1>
          Ask your documents. <br />
          See the sentence behind every answer.
        </h1>
        <p className="lede">
          Upload a PDF or a text file and ask about it in your own words. If the answer isn’t in there, you are told so
          instead of getting a guess.
        </p>
        <UploadButton onUpload={() => navigate('/documents')}>Upload a document</UploadButton>
        <Problems />
        {samples.length > 0 && (
          <section aria-labelledby="samples-title">
            <h2 id="samples-title">Nothing to upload right now? Take one of these.</h2>
            <ul className="sample-list">
              {samples.map((sample) => (
                <li key={sample.id}>
                  <button onClick={() => add(sample)} disabled={adding !== null}>
                    <strong>{sample.title}</strong>
                    <span>{sample.description}</span>
                    <ArrowRight aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
        <DemoNotice />
      </div>
      <MarkedPage />
    </div>
  )
}

function Question({ documents, samples, stats }) {
  const [documentIds, setDocumentIds] = useState(null)
  const ready = documents.filter(isSearchable)
  const reading = documents.filter((doc) => doc.status === 'processing')
  const suggestions = samples
    .map((sample) => ({ ...sample, doc: documents.find((doc) => doc.filename === sample.filename) }))
    .filter(({ doc }) => doc && doc.status !== 'failed')

  return (
    <div className="question">
      <h1>What do you want to know?</h1>
      <Composer
        onAsk={(question) => open(question, documentIds)}
        documentIds={documentIds}
        onLimit={setDocumentIds}
        placeholder="Ask about your documents"
        autoFocus
      />
      <p className="hint" role="status">
        {stats?.provider === 'local' && !stats.provider_ready ? (
          stats.provider_message
        ) : reading.length > 0 ? (
          <>
            Reading <Reading doc={reading[0]} /> {reading[0].progress}% done. You can already ask, the answer will wait.
          </>
        ) : ready.length > 0 ? (
          <>
            Searches {count(ready.length, 'document')}. <Link to="/documents">Add another one</Link>
          </>
        ) : (
          <>
            None of your documents can be searched yet. <Link to="/documents">See why</Link>
          </>
        )}
      </p>
      <Problems />
      {suggestions.length > 0 && (
        <div className="suggestions">
          {suggestions.map(({ id, title, questions }) => (
            <section key={id} aria-label={`Questions about the ${title}`}>
              <h2>{title}</h2>
              <ul>
                {questions.map((question) => (
                  <li key={question}>
                    <button onClick={() => open(question, null)}>
                      <span>{question}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
      <DemoNotice />
    </div>
  )
}

export default function Home() {
  const { documents, samples, stats } = useStore(library)
  if (!documents) return <p className="loading">Loading</p>
  return documents.length ? (
    <Question documents={documents} samples={samples} stats={stats} />
  ) : (
    <Welcome samples={samples} />
  )
}

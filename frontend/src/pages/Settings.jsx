import { Check, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { chats, removeAllChats } from '../chats.js'
import Confirm from '../components/Confirm.jsx'
import DemoNotice from '../components/DemoNotice.jsx'
import { refresh } from '../library.js'
import { useStore } from '../store.js'
import { savedTheme, setTheme } from '../theme.js'
import { count } from '../utils.js'

const KEY_SOURCE = { ui: 'saved here', env: 'set on the server' }

function AiForm({ saved, onSaved }) {
  const [form, setForm] = useState({
    provider: saved.provider,
    openai_chat_model: saved.openai_chat_model,
    openai_embed_model: saved.openai_embed_model,
    openai_api_key: '',
  })
  const [step, setStep] = useState('') // '' | saving | testing
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const cloud = form.provider === 'openai'
  const field = (name) => ({
    value: form[name],
    onChange: (event) => setForm({ ...form, [name]: event.target.value }),
  })

  async function save(changes) {
    setError('')
    setResult(null)
    try {
      setStep('saving')
      onSaved(await api.saveSettings(changes))
      setForm((current) => ({ ...current, openai_api_key: '' }))
      setStep('testing')
      setResult(await api.testSettings())
    } catch (problem) {
      setError(problem.message)
    } finally {
      setStep('')
      refresh()
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        save(form)
      }}
    >
      <fieldset disabled={step !== ''}>
        <legend>AI that reads and answers</legend>
        <label className="choice">
          <input
            type="radio"
            name="provider"
            value="local"
            checked={!cloud}
            disabled={!saved.local_ai_enabled}
            onChange={() => setForm({ ...form, provider: 'local' })}
          />
          <span>
            <strong>On this computer</strong>
            {saved.local_ai_enabled
              ? 'Free, works offline, and nothing leaves the machine. Needs about 5 GB of memory.'
              : 'Not available on this server.'}
          </span>
        </label>
        <label className="choice">
          <input
            type="radio"
            name="provider"
            value="openai"
            checked={cloud}
            onChange={() => setForm({ ...form, provider: 'openai' })}
          />
          <span>
            <strong>{saved.cloud_name}</strong>
            Usually faster and more accurate. Your documents and questions are sent to {saved.cloud_name}.
          </span>
        </label>
      </fieldset>
      {cloud ? (
        <fieldset className="fields" disabled={step !== ''}>
          <legend className="visually-hidden">{saved.cloud_name} account and models</legend>
          <label>
            API key
            <input
              type="password"
              autoComplete="off"
              spellCheck="false"
              placeholder={saved.openai_api_key_set ? saved.openai_api_key_masked : 'Paste your key'}
              {...field('openai_api_key')}
            />
            {saved.openai_api_key_set && (
              <small>
                A key is {KEY_SOURCE[saved.openai_api_key_source]}. Leave the field empty to keep it.{' '}
                {saved.openai_api_key_source === 'ui' && (
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => save({ ...form, openai_api_key: null, clear_openai_api_key: true })}
                  >
                    Remove it
                  </button>
                )}
              </small>
            )}
          </label>
          <label>
            Model that answers
            <input spellCheck="false" required {...field('openai_chat_model')} />
          </label>
          <label>
            Model that searches
            <input spellCheck="false" required {...field('openai_embed_model')} />
            <small>If you change it, your documents have to be read again.</small>
          </label>
        </fieldset>
      ) : (
        <p className="hint">
          Uses {saved.local_chat_model} to answer and {saved.local_embed_model} to search. Both are downloaded
          automatically.
        </p>
      )}
      <button className="button" disabled={step !== ''}>
        {{ '': 'Save and test', saving: 'Saving…', testing: 'Testing…' }[step]}
      </button>
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="test-result" role="status">
          <p>
            <strong>{result.ok ? 'Saved. Everything works.' : `Saved, but the test failed. ${result.message}`}</strong>
          </p>
          <ul>
            {result.checks.map((check) => (
              <li key={check.name} className={check.ok ? 'ok' : 'warning'}>
                {check.ok ? <Check aria-label="Passed" /> : <X aria-label="Failed" />}
                <span>
                  {check.name}: {check.detail}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </form>
  )
}

function Appearance() {
  const [theme, choose] = useState(savedTheme)
  return (
    <fieldset className="segments">
      <legend>Appearance</legend>
      {Object.entries({ '': 'Like the system', light: 'Light', dark: 'Dark' }).map(([value, label]) => (
        <label key={value}>
          <input
            type="radio"
            name="theme"
            checked={theme === value}
            onChange={() => {
              choose(value)
              setTheme(value)
            }}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  )
}

function History() {
  const { list } = useStore(chats)
  const [asking, setAsking] = useState(false)
  return (
    <section>
      <h2>Conversations</h2>
      <p>
        {list.length ? `${count(list.length, 'conversation')} saved in this browser only.` : 'Nothing is saved yet.'}
      </p>
      {list.length > 0 && asking && (
        <Confirm
          question={`Delete ${count(list.length, 'conversation')}?`}
          onNo={() => setAsking(false)}
          onYes={() => {
            removeAllChats()
            setAsking(false)
          }}
        />
      )}
      {list.length > 0 && !asking && (
        <button className="button quiet" onClick={() => setAsking(true)}>
          Delete all conversations
        </button>
      )}
    </section>
  )
}

export default function Settings() {
  const [saved, setSaved] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.settings().then(setSaved, (problem) => setError(problem.message))
  }, [])

  return (
    <div className="page settings">
      <h1>Settings</h1>
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {saved && !saved.read_only && <AiForm saved={saved} onSaved={setSaved} />}
      {saved?.read_only && (
        <section>
          <h2>AI that reads and answers</h2>
          <p>
            {saved.provider === 'openai' ? saved.cloud_name : 'On this server'}, with{' '}
            {saved.provider === 'openai' ? saved.openai_chat_model : saved.local_chat_model} to answer and{' '}
            {saved.provider === 'openai' ? saved.openai_embed_model : saved.local_embed_model} to search. It can’t be
            changed in the public demo.
          </p>
          <DemoNotice />
        </section>
      )}
      <Appearance />
      <History />
    </div>
  )
}

import { useEffect, useState } from 'react'
import { api } from '../api.js'

const OPENAI_CHAT_MODELS = ['gpt-4o-mini', 'gpt-4o', 'gpt-4.1-mini', 'gpt-4.1', 'gemini-flash-latest']
const OPENAI_EMBED_MODELS = ['text-embedding-3-small', 'text-embedding-3-large', 'gemini-embedding-001']

export default function Settings() {
  const [form, setForm] = useState(null)
  const [meta, setMeta] = useState(null)
  const [local, setLocal] = useState(null)
  const [localStatus, setLocalStatus] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState('')
  const [result, setResult] = useState(null)

  function apply(s) {
    setForm({ provider: s.provider, openai_chat_model: s.openai_chat_model, openai_embed_model: s.openai_embed_model })
    setLocal({ chat: s.local_chat_model, embed: s.local_embed_model, enabled: s.local_ai_enabled })
    setMeta({ set: s.openai_api_key_set, masked: s.openai_api_key_masked, source: s.openai_api_key_source })
  }

  useEffect(() => {
    api.settings().then(apply).catch((e) => setError(e.message))
    api.localStatus().then(setLocalStatus).catch(() => setLocalStatus(null))
  }, [])

  const provider = form ? form.provider : null
  const localReady = localStatus ? localStatus.ready : false
  useEffect(() => {
    if (provider !== 'local' || localReady) return undefined
    const timer = setInterval(() => {
      api.localStatus().then(setLocalStatus).catch(() => {})
    }, 3000)
    return () => clearInterval(timer)
  }, [provider, localReady])

  if (!form) return error ? <div className="notice notice-error" role="alert">{error}</div> : <p className="muted">Loading…</p>

  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setSaved(false) }

  async function save(extra = {}) {
    const payload = { ...form, ...extra }
    if (apiKey.trim()) payload.openai_api_key = apiKey.trim()
    const s = await api.saveSettings(payload)
    apply(s)
    setApiKey('')
    return s
  }

  async function onSave(e) {
    e.preventDefault()
    setBusy('save'); setError(''); setSaved(false)
    try {
      await save()
      setSaved(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  async function onTest() {
    setBusy('test'); setError(''); setResult(null); setSaved(false)
    try {
      await save()
      setResult(await api.testSettings())
      api.localStatus().then(setLocalStatus).catch(() => {})
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  async function onClearKey() {
    setBusy('clear'); setError('')
    try {
      await save({ clear_openai_api_key: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  const keyPlaceholder = meta.set
    ? `Saved key ${meta.masked}${meta.source === 'env' ? ' (from environment)' : ''}. Type to replace.`
    : 'sk-…'

  return (
    <div>
      <h1>Settings</h1>
      <form onSubmit={onSave} className="form">
        <fieldset className="choice">
          <legend>Model provider</legend>
          {local.enabled && (
          <label className={`choice-item${form.provider === 'local' ? ' selected' : ''}`}>
            <input type="radio" name="provider" value="local" checked={form.provider === 'local'} onChange={set('provider')} />
            <span><strong>Local AI</strong><br /><span className="muted">Runs on this computer. Your documents never leave it.</span></span>
          </label>
          )}
          <label className={`choice-item${form.provider === 'openai' ? ' selected' : ''}`}>
            <input type="radio" name="provider" value="openai" checked={form.provider === 'openai'} onChange={set('provider')} />
            <span><strong>OpenAI</strong><br /><span className="muted">Document text is sent to the OpenAI API.</span></span>
          </label>
        </fieldset>

        {form.provider === 'local' ? (
          <div className="info-panel">
            <p>Nothing to set up. The local AI starts with the app and downloads its models automatically on the first run.</p>
            <p className="muted small">Answers: {local.chat} · Search: {local.embed}</p>
            {localStatus && (
              <p className={`status-line ${localStatus.ready ? 'status-ok' : 'status-wait'}`} role="status">{localStatus.message}</p>
            )}
          </div>
        ) : (
          <>
            <label className="field">API key
              <input type="password" autoComplete="off" value={apiKey} placeholder={keyPlaceholder} onChange={(e) => { setApiKey(e.target.value); setSaved(false) }} />
              <span className="hint">Stored in the app's database on your machine and never sent back to the browser.</span>
            </label>
            {meta.source === 'ui' && (
              <button type="button" className="btn btn-quiet" onClick={onClearKey} disabled={!!busy}>Remove saved key</button>
            )}
            <label className="field">Chat model
              <input list="openai-chat" value={form.openai_chat_model} onChange={set('openai_chat_model')} spellCheck="false" />
              <datalist id="openai-chat">{OPENAI_CHAT_MODELS.map((m) => <option key={m} value={m} />)}</datalist>
            </label>
            <label className="field">Embedding model
              <input list="openai-embed" value={form.openai_embed_model} onChange={set('openai_embed_model')} spellCheck="false" />
              <datalist id="openai-embed">{OPENAI_EMBED_MODELS.map((m) => <option key={m} value={m} />)}</datalist>
            </label>
          </>
        )}

        <p className="hint">
          Documents are searchable only with the provider they were indexed with.
          After switching, upload your documents again.
        </p>

        <div className="actions">
          <button className="btn btn-primary" type="submit" disabled={!!busy}>{busy === 'save' ? 'Saving…' : 'Save settings'}</button>
          <button className="btn" type="button" onClick={onTest} disabled={!!busy}>{busy === 'test' ? 'Testing…' : 'Save and test connection'}</button>
          {saved && <span className="saved" role="status">Settings saved</span>}
        </div>
      </form>

      {error && <div className="notice notice-error" role="alert">{error}</div>}
      {result && (
        <div className={`notice ${result.ok ? 'notice-ok' : 'notice-error'}`} role="status">
          <strong>{result.message}</strong>
          <ul className="checks">
            {result.checks.map((c) => (
              <li key={c.name} className={c.ok ? 'check-ok' : 'check-bad'}>
                <span aria-hidden="true">{c.ok ? '✓' : '✕'}</span> <strong>{c.name}:</strong> {c.detail}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

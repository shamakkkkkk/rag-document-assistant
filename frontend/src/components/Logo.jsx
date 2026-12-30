/** Two lines of text, one of them marked. The same drawing as public/favicon.svg. */
export default function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" aria-hidden="true">
      <rect className="logo-page" width="32" height="32" rx="8" />
      <path className="logo-text" d="M8 8.5h16M8 23.5h10" />
      <path className="logo-mark" d="M5.5 12.6 26.8 12l-.5 7.6-21.2.5z" />
    </svg>
  )
}

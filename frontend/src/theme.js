/** '' follows the system. The script in index.html applies the saved choice before the first paint. */
export const savedTheme = () => document.documentElement.dataset.theme ?? ''

export function setTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme
  else delete document.documentElement.dataset.theme
  try {
    if (theme) localStorage.setItem('theme', theme)
    else localStorage.removeItem('theme')
  } catch {
    // Storage is blocked: the choice lasts until the page is closed.
  }
}

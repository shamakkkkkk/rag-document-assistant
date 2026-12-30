import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/onest'
import '@fontsource-variable/literata'
import './styles/base.css'
import './styles/shell.css'
import './styles/home.css'
import './styles/chat.css'
import './styles/documents.css'
import './styles/settings.css'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

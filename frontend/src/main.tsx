import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import AuthRoot from './auth/AuthRoot.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthRoot />
  </StrictMode>,
)

// Standalone entry for the statistics page (frontend/statistics.html), kept
// separate from the main app until the two are joined by routing.

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { StatisticsPage } from './StatisticsPage'
import './statistics.css'

createRoot(document.getElementById('stats-root')!).render(
  <StrictMode>
    <StatisticsPage />
  </StrictMode>,
)

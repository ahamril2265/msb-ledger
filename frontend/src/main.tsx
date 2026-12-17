import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { MantineProvider, createTheme, localStorageColorSchemeManager } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import { BrowserRouter } from 'react-router-dom'
import '@mantine/core/styles.css'
import '@mantine/notifications/styles.css'
import '@mantine/dates/styles.css'
import './styles.css'
import { AppProvider } from './app-context'
import App from './App'
import { PORTAL } from './api'
import PortalChooser from './pages/PortalChooser'

const theme = createTheme({
  primaryColor: 'blue',
  fontFamily: 'Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
  headings: { fontFamily: 'Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif', fontWeight: '650' },
  defaultRadius: 'md',
  colors: {
    blue: ['#e8f1fd', '#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#257de0', '#2370cd', '#1b64be', '#1757ac', '#0f4a96'],
  },
})

// light / dark choice is kept in this browser and shared by /admin, /sales and /pos
const colorSchemeManager = localStorageColorSchemeManager({ key: 'msb.color-scheme' })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} defaultColorScheme="light" colorSchemeManager={colorSchemeManager}>
      <Notifications position="top-right" />
      {PORTAL ? <BrowserRouter basename={'/' + PORTAL}>
        <AppProvider>
          <App />
        </AppProvider>
      </BrowserRouter> : <PortalChooser />}
    </MantineProvider>
  </StrictMode>,
)

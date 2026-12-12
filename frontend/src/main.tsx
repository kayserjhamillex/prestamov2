import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { Toaster, toast } from 'sonner'
import App from './App'
import './index.css'
import { iniciarOffline } from './lib/offline'

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
})

// Service worker solo en producción: en desarrollo interferiría con el recargado de Vite.
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js'))
}
iniciarOffline((r) => {
  if (r.enviados) {
    toast.success(`Se enviaron ${r.enviados} operación(es) guardadas sin señal`)
    queryClient.invalidateQueries({ queryKey: ['ruta'] })
    queryClient.invalidateQueries({ queryKey: ['caja'] })
  }
  if (r.rechazados) toast.error(`${r.rechazados} operación(es) fueron rechazadas: revise la ruta`)
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <App />
        <Toaster richColors position="top-right" />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { ToastProvider } from './components/Toast';
import { ApiError } from './lib/api';
import { GeoProvider } from './lib/geo';
import { NavProvider, type Screen, type Tab } from './lib/nav';
import { getStartParam, initTelegram } from './lib/telegram';
import './index.css';

initTelegram();

/** Deep links: t.me/<bot>/<app>?startapp=listing_12 | trip_3 | service_5 | profile */
function initialRoute(): { tab?: Tab; stack?: Screen[] } {
  const param = getStartParam();
  if (!param) return {};
  const [kind, rawId] = param.split('_');
  const id = Number(rawId);
  if (kind === 'profile') return { tab: 'profile' };
  if (!Number.isFinite(id) || id <= 0) return {};
  if (kind === 'listing') return { tab: 'board', stack: [{ name: 'listing', id }] };
  if (kind === 'trip') return { tab: 'trips', stack: [{ name: 'trip', id }] };
  if (kind === 'service') return { tab: 'services', stack: [{ name: 'service', id }] };
  return {};
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <NavProvider initial={initialRoute()}>
          <GeoProvider>
            <App />
          </GeoProvider>
        </NavProvider>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);

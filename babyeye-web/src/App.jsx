
import { BrowserRouter, useLocation } from 'react-router-dom'

import PushCenter from './components/common/PushCenter'
import { NotificationProvider } from './contexts/NotificationContext'
import AppRouter from './routes/AppRouter'
import HomeReturnLink from './components/common/HomeReturnLink'
import { AuthProvider, useAuth } from './contexts/AuthContext'

function AppLayout() {
  const { user, loading } = useAuth()

  const home = useLocation().pathname === '/'
  return (
    <div className={`min-h-screen ${home ? 'bg-[#F5F7FA] text-slate-900' : 'bg-[#0B1020] text-white'}`}>
      <div
        className={`mx-auto min-h-screen max-w-[430px] ${home ? 'bg-[#F5F7FA]' : 'bg-[#0B1020]'} ${
          user ? 'pb-8' : ''
        }`}
      >
        {!loading && user && <HomeReturnLink />}
        <PushCenter />
        <AppRouter />
      </div>

    </div>
  )
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <NotificationProvider><AppLayout /></NotificationProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App

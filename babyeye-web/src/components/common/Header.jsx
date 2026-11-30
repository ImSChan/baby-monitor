import { Link, useNavigate } from 'react-router-dom'
import { Bell, Settings } from 'lucide-react'
import { useNotifications } from '../../contexts/NotificationContext'

function Header({ title = 'Baby Monitor', subtitle = '실시간 영아 상태 모니터링', showSettings = false, actionsOnly = false }) {
  const unreadCount=useNotifications()?.unreadCount || 0
  const navigate=useNavigate()
  return <header className={`mb-5 flex items-center gap-3 ${actionsOnly?'justify-end':'justify-between'}`}>
    {!actionsOnly&&<div className="min-w-0"><p className="text-sm text-slate-600">{subtitle}</p><h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">{title}</h1></div>}
    <div className="flex shrink-0 items-center gap-2">
      <button type="button" onClick={()=>navigate('/notifications')} aria-label={unreadCount>0?'알림 (새 알림 있음)':'알림'} className="flex h-11 touch-manipulation items-center justify-center gap-1.5 rounded-2xl border border-slate-200 bg-white px-3 text-slate-700 shadow-sm">
        <span className="pointer-events-none relative"><Bell size={20}/>{unreadCount>0&&<span aria-hidden="true" data-testid="notification-unread-dot" className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-red-500 ring-2 ring-white"/>}</span>
        <span className="pointer-events-none text-xs font-medium">알림</span>
      </button>
      {showSettings&&<Link to="/settings" aria-label="설정" className="flex h-11 w-11 items-center justify-center rounded-2xl border border-slate-200 bg-white text-slate-700 shadow-sm"><Settings size={20}/></Link>}
    </div>
  </header>
}
export default Header

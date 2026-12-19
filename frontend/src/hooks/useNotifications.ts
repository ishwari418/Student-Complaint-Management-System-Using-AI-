import { useCallback, useEffect, useState } from 'react'
import { api } from '../services/api'
import type { NotificationItem } from '../types'

export function useNotifications(enabled: boolean) {
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [loading, setLoading] = useState(false)

  const refresh = useCallback(async () => {
    if (!enabled) return
    setLoading(true)
    try {
      const data = await api.get<{ unread_count: number; items: NotificationItem[] }>('/notifications')
      setItems(data.items)
      setUnreadCount(data.unread_count)
    } catch {
      // ignore transient errors
    } finally {
      setLoading(false)
    }
  }, [enabled])

  useEffect(() => {
    if (!enabled) return
    refresh()
    // Lightweight 30s polling (avoids persistent WebSocket cost on small AWS deployments)
    const id = setInterval(refresh, 30000)
    return () => clearInterval(id)
  }, [enabled, refresh])

  const markRead = useCallback(
    async (id: string) => {
      await api.post(`/notifications/${id}/read`)
      await refresh()
    },
    [refresh],
  )

  const markAllRead = useCallback(async () => {
    await api.post('/notifications/read-all')
    await refresh()
  }, [refresh])

  return { items, unreadCount, loading, refresh, markRead, markAllRead }
}

import { useEffect, useState } from 'react'
import { Bot, ShoppingBag, Send, UtensilsCrossed } from 'lucide-react'

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000'

async function readEvents(response, onEvent) {
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}))
    throw new Error(typeof detail === 'string' ? detail : 'Request failed.')
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let pending = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      pending += value
      let end = pending.indexOf('\n\n')
      while (end >= 0) {
        const frame = pending.slice(0, end)
        const name = frame.match(/^event: (.+)$/m)?.[1]
        const data = frame.match(/^data: (.+)$/m)?.[1]
        if (name && data) onEvent(name, JSON.parse(data))
        pending = pending.slice(end + 2)
        end = pending.indexOf('\n\n')
      }
    }
  } finally {
    await reader.cancel()
  }
}

export default function App() {
  const [token, setToken] = useState(localStorage.getItem('twiggy-token') || '')
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hi! Tell me what you would like to eat and I will keep your dietary and allergy limits safe.' },
  ])
  const [input, setInput] = useState('')
  const [cart, setCart] = useState(null)
  const [preview, setPreview] = useState(null)
  const [sessionId, setSessionId] = useState('')
  const [trace, setTrace] = useState([])
  const [draft, setDraft] = useState('')
  const [highValue, setHighValue] = useState(false)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState('')
  const [chatInterrupted, setChatInterrupted] = useState(false)
  const [error, setError] = useState('')
  const [order, setOrder] = useState(null)
  const orderId = order?.order_id

  useEffect(() => {
    async function init() {
      if (!token) {
        const response = await fetch(`${API}/api/eval/token`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 }),
        })
        if (!response.ok) throw new Error('Could not start a Twiggy session.')
        const data = await response.json()
        setToken(data.token)
        localStorage.setItem('twiggy-token', data.token)
      }
    }
    init().catch((failure) => setError(failure.message))
  }, [token])

  useEffect(() => {
    if (!token || !orderId) return
    const controller = new AbortController()
    let retry
    let finished = false
    async function connect() {
      try {
        const response = await fetch(`${API}/api/orders/${encodeURIComponent(orderId)}/stream`, {
          headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
        })
        await readEvents(response, (event, data) => {
          if (event !== 'order') return
          setOrder(data)
          finished = ['DELIVERED', 'CANCELLED'].includes(data.status)
        })
      } catch (failure) {
        if (controller.signal.aborted) return
        setError(failure.message)
      }
      if (!finished && !controller.signal.aborted) retry = setTimeout(connect, 5000)
    }
    connect()
    return () => {
      controller.abort()
      clearTimeout(retry)
    }
  }, [orderId, token])

  async function api(path, options = {}) {
    const response = await fetch(`${API}${path}`, {
      ...options,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(options.headers || {}) },
    })
    if (response.status === 401) {
      localStorage.removeItem('twiggy-token')
      setToken('')
      setSessionId('')
      setCart(null)
      setPreview(null)
      setOrder(null)
      throw new Error('Your session expired. Send your message again when the new session is ready.')
    }
    return response
  }

  async function send(text) {
    if (!text || busy || !token) return
    setBusy(true)
    setProgress('Chatbot is working…')
    setChatInterrupted(false)
    setError('')
    setTrace([])
    setDraft('')
    setMessages((old) => [...old, { role: 'user', text }])
    let complete = false
    let freshPreview = false
    let recordedOrder = null
    try {
      const response = await api('/api/agent/chat', {
        method: 'POST',
        body: JSON.stringify({ message: text, session_id: sessionId || null, stream: true }),
      })
      await readEvents(response, (event, data) => {
        if (event === 'session') setSessionId(data.session_id)
        if (event === 'status') setProgress(data.message)
        if (event === 'tool_started') {
          setProgress(`Running ${data.tool.replaceAll('_', ' ')}…`)
          setTrace((current) => [...current, { ...data, status: 'running' }])
        }
        if (event === 'tool') setTrace((current) => current.some((entry) => entry.id === data.id)
          ? current.map((entry) => entry.id === data.id ? data : entry) : [...current, data])
        if (event === 'cart') setCart(data)
        if (event === 'preview') {
          freshPreview = Boolean(data)
          if (data) setHighValue(false)
          setPreview(data)
        }
        if (event === 'order') {
          recordedOrder = data
          setOrder(data)
        }
        if (event === 'response_delta') setDraft((current) => current + data.text)
        if (event === 'error') throw new Error(data.message)
        if (event === 'result') {
          complete = true
          setDraft('')
          setHighValue(data.requires_high_value_approval)
          setPreview((current) => data.requires_confirmation ? data.preview || current : null)
          setMessages((old) => [...old, { role: 'assistant', text: data.reply }])
          if (data.order) setOrder(data.order)
        }
      })
      if (!complete) throw new Error('The connection was interrupted. Would you like to check your cart or latest order?')
    } catch (failure) {
      if (!freshPreview) setPreview(null)
      setDraft('')
      setTrace((current) => current.map((entry) =>
        entry.status === 'running' ? { ...entry, status: 'interrupted' } : entry))
      setChatInterrupted(true)
      const followup = recordedOrder?.order_id
        ? `Order ${recordedOrder.order_id} is recorded. You can check its current status below.`
        : freshPreview
          ? 'Your checkout preview is ready. Would you like to confirm it or change your cart?'
          : failure instanceof TypeError
            ? 'The connection was interrupted. Would you like to check your cart or latest order?'
            : failure.message
      setMessages((old) => [...old, { role: 'assistant', text: followup }])
    } finally {
      setBusy(false)
      setProgress('')
    }
  }

  function sendMessage(event) {
    event.preventDefault()
    if (!input.trim() || busy || !token) return
    send(input.trim())
    setInput('')
  }

  async function loadCart() {
    try {
      const response = await api('/api/cart')
      if (!response.ok) throw new Error('Could not load the cart.')
      setCart(await response.json())
    } catch (failure) {
      setError(failure.message)
    }
  }

  async function loadLatestOrder() {
    try {
      const response = await api('/api/orders')
      if (!response.ok) throw new Error('Could not load your latest order.')
      const [latest] = await response.json()
      if (latest) setOrder(latest)
      else setMessages((old) => [...old, { role: 'assistant', text: 'There are no orders on this account yet.' }])
    } catch (failure) {
      setError(failure.message)
    }
  }

  return (
    <main className="min-h-screen bg-slate-950 text-white">
      <header className="border-b border-white/10 px-6 py-4">
        <div className="mx-auto flex max-w-6xl items-center gap-3">
          <div className="rounded-xl bg-orange-500 p-2"><UtensilsCrossed size={22} /></div>
          <div><h1 className="font-bold">Chatbot</h1><p className="text-xs text-slate-400">Safe AI food ordering</p></div>
          {sessionId && <button disabled={busy} className="ml-auto text-sm text-slate-300"
            onClick={() => {
              setSessionId('')
              setMessages([])
              setTrace([])
              setPreview(null)
              setError('')
              setChatInterrupted(false)
            }}>
            New chat
          </button>}
        </div>
      </header>

      <div className="mx-auto grid max-w-6xl gap-6 px-6 py-6 lg:grid-cols-[1fr_340px]">
        <section className="flex min-h-[70vh] flex-col rounded-2xl border border-white/10 bg-slate-900">
          <div className="flex-1 space-y-4 p-5">
            {messages.map((message, index) => (
              <div key={index} className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-xl rounded-2xl px-4 py-3 ${message.role === 'user' ? 'bg-orange-500' : 'bg-slate-800'}`}>
                  {message.text}
                </div>
              </div>
            ))}
            {draft && <div className="max-w-xl rounded-2xl bg-slate-800 px-4 py-3">{draft}</div>}
          </div>
          {trace.length > 0 && <ul className="px-5 pb-3 text-xs text-slate-400" aria-label="Tool activity">
            {trace.map((entry, index) => <li key={`${entry.id}-${index}`}>
              {entry.tool} · {entry.code || entry.status}
              {entry.duration_ms != null && ` · ${entry.duration_ms} ms`}
            </li>)}
          </ul>}
          {busy && <p className="flex items-center gap-2 px-5 pb-3 text-sm text-slate-400" role="status">
            <span aria-hidden="true" className="h-4 w-4 animate-spin rounded-full border-2 border-slate-600 border-t-orange-400 motion-reduce:animate-none" />
            {progress}
          </p>}
          {chatInterrupted && !busy && <div className="flex gap-3 px-5 pb-3 text-sm text-orange-300">
            <button type="button" onClick={loadCart}>Check cart</button>
            <button type="button" onClick={loadLatestOrder}>Check latest order</button>
          </div>}
          {error && <p className="px-5 pb-3 text-sm text-orange-300" role="alert">{error}</p>}
          <form onSubmit={sendMessage} className="border-t border-white/10 p-4">
            <div className="flex gap-3">
              <input value={input} onChange={(event) => setInput(event.target.value)}
                className="flex-1 rounded-xl border border-white/10 bg-slate-950 px-4 py-3 outline-none focus:border-orange-500"
                placeholder="Order something spicy under ₹300..." />
              <button disabled={!token || busy} className="rounded-xl bg-orange-500 p-3 disabled:opacity-50" aria-label="Send"><Send size={20} /></button>
            </div>
          </form>
        </section>

        <aside className="space-y-4">
          <div className="rounded-2xl border border-white/10 bg-slate-900 p-5">
            <button onClick={loadCart} className="flex w-full items-center gap-2 font-semibold"><ShoppingBag size={18} /> View cart</button>
            {cart && <div className="mt-4 text-sm text-slate-300">
              <p>{cart.items?.length || 0} items</p><p className="mt-1 text-lg text-white">₹{cart.total}</p>
              <button onClick={() => send("Preview my order")} disabled={busy || !token} className="mt-4 w-full rounded-lg bg-white px-3 py-2 font-semibold text-slate-950">Preview order</button>
            </div>}
          </div>
          {order && <div className="rounded-2xl border border-white/10 bg-slate-900 p-5" aria-live="polite">
            <p className="font-semibold">Order {order.order_id}</p>
            <p className="mt-1 text-sm text-slate-300">{order.status.replaceAll('_', ' ')}</p>
          </div>}
          {preview?.cart && (
            <div className="rounded-2xl border border-orange-500/30 bg-orange-500/10 p-5">
              <div className="flex items-center gap-2"><Bot size={18} /><h2 className="font-semibold">Order preview</h2></div>
              <p className="mt-3 text-2xl font-bold">₹{preview.final_payable}</p>
              <p className="mt-1 text-sm text-slate-300">ETA: {preview.eta_minutes} minutes</p>
              <ul className="mt-2 text-sm text-slate-300">
                {preview.cart.items.map((item) => <li key={item.item_id}>
                  {item.quantity} × {item.name} · ₹{item.line_total}
                </li>)}
              </ul>
              <p className="mt-2 text-sm text-slate-300">
                Delivery ₹{preview.cart.delivery_fee} · Taxes ₹{preview.cart.taxes}
              </p>
              <p className="mt-3 text-xs text-slate-400">Explicit confirmation is required before placement.</p>
              <button disabled={busy} onClick={() => send(highValue ? "Confirm high-value order" : "Confirm the order")}
                className="mt-3 rounded-lg bg-orange-500 px-3 py-2 text-sm font-semibold disabled:opacity-50">
                {highValue ? 'Confirm high-value order' : 'Confirm order'}
              </button>
            </div>
          )}
        </aside>
      </div>
    </main>
  )
}

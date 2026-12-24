import { useEffect, useState } from 'react'
import { Bot, ShoppingBag, Send, UtensilsCrossed } from 'lucide-react'

const API = 'http://localhost:8000'

export default function App() {
  const [token, setToken] = useState(localStorage.getItem('twiggy-token') || '')
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hi! Tell me what you would like to eat and I will keep your dietary and allergy limits safe.' },
  ])
  const [input, setInput] = useState('')
  const [cart, setCart] = useState(null)
  const [preview, setPreview] = useState(null)

  useEffect(() => {
    async function init() {
      if (!token) {
        const response = await fetch(`${API}/api/eval/token`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 }),
        })
        const data = await response.json()
        setToken(data.token)
        localStorage.setItem('twiggy-token', data.token)
      }
    }
    init()
  }, [token])

  async function api(path, options = {}) {
    const response = await fetch(`${API}${path}`, {
      ...options,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(options.headers || {}) },
    })
    return response.json()
  }

  async function sendMessage(event) {
    event.preventEvent?.()
    event.preventDefault()
    if (!input.trim()) return
    const text = input.trim()
    setMessages((old) => [...old, { role: 'user', text }])
    setInput('')
    const data = await api('/api/agent/chat', {
      method: 'POST',
      body: JSON.stringify({ message: text }),
    })
    setMessages((old) => [...old, { role: 'assistant', text: data.reply || 'No safe match found.' }])
  }

  async function loadCart() {
    setCart(await api('/api/cart'))
  }

  async function previewOrder() {
    const data = await api('/api/orders/preview', { method: 'POST' })
    setPreview(data)
  }

  return (
    <main className="min-h-screen bg-slate-950 text-white">
      <header className="border-b border-white/10 px-6 py-4">
        <div className="mx-auto flex max-w-6xl items-center gap-3">
          <div className="rounded-xl bg-orange-500 p-2"><UtensilsCrossed size={22} /></div>
          <div><h1 className="font-bold">Twiggy Genie</h1><p className="text-xs text-slate-400">Safe AI food ordering</p></div>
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
          </div>
          <form onSubmit={sendMessage} className="border-t border-white/10 p-4">
            <div className="flex gap-3">
              <input value={input} onChange={(event) => setInput(event.target.value)}
                className="flex-1 rounded-xl border border-white/10 bg-slate-950 px-4 py-3 outline-none focus:border-orange-500"
                placeholder="Order something spicy under ₹300..." />
              <button className="rounded-xl bg-orange-500 p-3" aria-label="Send"><Send size={20} /></button>
            </div>
          </form>
        </section>

        <aside className="space-y-4">
          <div className="rounded-2xl border border-white/10 bg-slate-900 p-5">
            <button onClick={loadCart} className="flex w-full items-center gap-2 font-semibold"><ShoppingBag size={18} /> View cart</button>
            {cart && <div className="mt-4 text-sm text-slate-300">
              <p>{cart.items?.length || 0} items</p><p className="mt-1 text-lg text-white">₹{cart.total}</p>
              <button onClick={previewOrder} className="mt-4 w-full rounded-lg bg-white px-3 py-2 font-semibold text-slate-950">Preview order</button>
            </div>}
          </div>
          {preview?.cart && (
            <div className="rounded-2xl border border-orange-500/30 bg-orange-500/10 p-5">
              <div className="flex items-center gap-2"><Bot size={18} /><h2 className="font-semibold">Order preview</h2></div>
              <p className="mt-3 text-2xl font-bold">₹{preview.final_payable}</p>
              <p className="mt-1 text-sm text-slate-300">ETA: {preview.eta_minutes} minutes</p>
              <p className="mt-3 text-xs text-slate-400">Explicit confirmation is required before placement.</p>
            </div>
          )}
        </aside>
      </div>
    </main>
  )
}

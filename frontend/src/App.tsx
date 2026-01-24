import { useState, useRef, useEffect } from 'react'

// Types
interface WorldState {
  capital: number
  total_patrimony: number
  employment_status: string
  envelopes: Array<{ type: string; broker: string; value: number }>
  debts: Array<{ type: string; remaining: number }>
}

interface Message {
  role: 'user' | 'assistant'
  content: string
}

// Styles
const styles = {
  container: {
    minHeight: '100vh',
    display: 'flex',
    backgroundColor: '#0f172a',
    color: '#f1f5f9',
  },
  startScreen: {
    minHeight: '100vh',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'column' as const,
    gap: '20px',
    padding: '20px',
  },
  title: {
    fontSize: '2.5rem',
    fontWeight: 'bold',
    color: 'white',
    margin: 0,
  },
  subtitle: {
    color: '#94a3b8',
    textAlign: 'center' as const,
    maxWidth: '400px',
  },
  button: {
    backgroundColor: '#2563eb',
    color: 'white',
    padding: '12px 32px',
    borderRadius: '8px',
    border: 'none',
    cursor: 'pointer',
    fontSize: '1rem',
    fontWeight: '600',
  },
  chatPanel: {
    width: '50%',
    borderRight: '1px solid #334155',
    display: 'flex',
    flexDirection: 'column' as const,
    height: '100vh',
  },
  chatHeader: {
    padding: '16px',
    borderBottom: '1px solid #334155',
  },
  messagesContainer: {
    flex: 1,
    overflowY: 'auto' as const,
    padding: '16px',
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '12px',
  },
  messageUser: {
    alignSelf: 'flex-end',
    backgroundColor: '#2563eb',
    padding: '10px 16px',
    borderRadius: '12px',
    maxWidth: '80%',
  },
  messageAssistant: {
    alignSelf: 'flex-start',
    backgroundColor: '#334155',
    padding: '10px 16px',
    borderRadius: '12px',
    maxWidth: '80%',
  },
  inputContainer: {
    padding: '16px',
    borderTop: '1px solid #334155',
    display: 'flex',
    gap: '8px',
  },
  input: {
    flex: 1,
    backgroundColor: '#1e293b',
    border: '1px solid #334155',
    borderRadius: '8px',
    padding: '12px',
    color: 'white',
    fontSize: '1rem',
  },
  dashboardPanel: {
    width: '50%',
    padding: '24px',
    overflowY: 'auto' as const,
  },
  card: {
    backgroundColor: '#1e293b',
    borderRadius: '12px',
    padding: '20px',
    marginBottom: '16px',
  },
  cardTitle: {
    color: '#94a3b8',
    fontSize: '0.875rem',
    marginBottom: '8px',
  },
  patrimonyPositive: {
    fontSize: '2.5rem',
    fontWeight: 'bold',
    color: '#4ade80',
    margin: 0,
  },
  patrimonyNegative: {
    fontSize: '2.5rem',
    fontWeight: 'bold',
    color: '#f87171',
    margin: 0,
  },
}

// Format money
function formatMoney(n: number): string {
  return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(n)
}

function App() {
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [worldState, setWorldState] = useState<WorldState | null>(null)
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // Auto-scroll
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Start session
  const startSession = async () => {
    try {
      const res = await fetch('/api/onboarding/start', { method: 'POST' })
      const data = await res.json()
      setSessionId(data.session_id)
      setMessages([{ role: 'assistant', content: data.welcome_message }])
    } catch (e) {
      console.error(e)
    }
  }

  // Send message
  const sendMessage = async () => {
    if (!sessionId || !input.trim() || isLoading) return

    const text = input
    setInput('')
    setMessages(prev => [...prev, { role: 'user', content: text }])
    setIsLoading(true)

    try {
      const res = await fetch(`/api/onboarding/${sessionId}/message`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text })
      })
      const data = await res.json()
      setMessages(prev => [...prev, { role: 'assistant', content: data.message }])
      if (data.world_state_summary) {
        setWorldState(data.world_state_summary)
      }
    } catch (e) {
      console.error(e)
      setMessages(prev => [...prev, { role: 'assistant', content: "Erreur, réessaie." }])
    } finally {
      setIsLoading(false)
    }
  }

  // Handle Enter key
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  // Start screen
  if (!sessionId) {
    return (
      <div style={styles.startScreen}>
        <h1 style={styles.title}>Life Trajectory Simulator</h1>
        <p style={styles.subtitle}>
          Simule ta trajectoire financière en discutant naturellement.
          Décris ta situation et explore différents scénarios.
        </p>
        <button style={styles.button} onClick={startSession}>
          Commencer
        </button>
      </div>
    )
  }

  // Main app
  return (
    <div style={styles.container}>
      {/* Chat */}
      <div style={styles.chatPanel}>
        <div style={styles.chatHeader}>
          <h2 style={{ margin: 0, color: 'white' }}>Onboarding</h2>
          <p style={{ margin: '4px 0 0', color: '#94a3b8', fontSize: '0.875rem' }}>
            Décris ta situation financière
          </p>
        </div>

        <div style={styles.messagesContainer}>
          {messages.map((msg, i) => (
            <div key={i} style={msg.role === 'user' ? styles.messageUser : styles.messageAssistant}>
              {msg.content}
            </div>
          ))}
          {isLoading && (
            <div style={styles.messageAssistant}>...</div>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div style={styles.inputContainer}>
          <input
            style={styles.input}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ex: J'ai un PEA avec 25000€..."
            disabled={isLoading}
          />
          <button style={styles.button} onClick={sendMessage} disabled={isLoading}>
            Envoyer
          </button>
        </div>
      </div>

      {/* Dashboard */}
      <div style={styles.dashboardPanel}>
        <h2 style={{ color: 'white', marginTop: 0 }}>Ton Profil</h2>

        {!worldState ? (
          <div style={{ textAlign: 'center', color: '#64748b', marginTop: '100px' }}>
            <div style={{ fontSize: '4rem', marginBottom: '16px' }}>📊</div>
            <p>Ton profil apparaîtra ici</p>
          </div>
        ) : (
          <>
            {/* Patrimony */}
            <div style={styles.card}>
              <p style={styles.cardTitle}>Patrimoine net</p>
              <p style={worldState.total_patrimony >= 0 ? styles.patrimonyPositive : styles.patrimonyNegative}>
                {formatMoney(worldState.total_patrimony)}
              </p>
            </div>

            {/* Status */}
            <div style={styles.card}>
              <p style={styles.cardTitle}>Statut</p>
              <p style={{ color: 'white', fontSize: '1.25rem', margin: 0 }}>
                {worldState.employment_status === 'student' ? 'Étudiant' :
                 worldState.employment_status === 'employed' ? 'Salarié' :
                 worldState.employment_status}
              </p>
            </div>

            {/* Envelopes */}
            {worldState.envelopes.length > 0 && (
              <div style={styles.card}>
                <p style={styles.cardTitle}>Placements</p>
                {worldState.envelopes.map((env, i) => (
                  <div key={i} style={{ display: 'flex', justifyContent: 'space-between', marginTop: '8px' }}>
                    <span style={{ color: 'white' }}>{env.type} {env.broker && `(${env.broker})`}</span>
                    <span style={{ color: '#4ade80' }}>{formatMoney(env.value)}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Debts */}
            {worldState.debts.length > 0 && (
              <div style={styles.card}>
                <p style={styles.cardTitle}>Dettes</p>
                {worldState.debts.map((debt, i) => (
                  <div key={i} style={{ display: 'flex', justifyContent: 'space-between', marginTop: '8px' }}>
                    <span style={{ color: 'white' }}>
                      {debt.type === 'student_loan' ? 'Prêt étudiant' : debt.type}
                    </span>
                    <span style={{ color: '#f87171' }}>-{formatMoney(debt.remaining)}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

export default App

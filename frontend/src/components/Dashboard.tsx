import { WorldState } from '../App'

interface DashboardProps {
  worldState: WorldState | null
}

// Format number as currency
function formatMoney(amount: number): string {
  return new Intl.NumberFormat('fr-FR', {
    style: 'currency',
    currency: 'EUR',
    maximumFractionDigits: 0
  }).format(amount)
}

// Translate employment status
function translateStatus(status: string): string {
  const translations: Record<string, string> = {
    student: 'Étudiant',
    employed: 'Salarié',
    freelance: 'Freelance',
    unemployed: 'Sans emploi',
    entrepreneur: 'Entrepreneur',
    retired: 'Retraité'
  }
  return translations[status] || status
}

// Translate envelope type
function translateEnvelopeType(type: string): string {
  const translations: Record<string, string> = {
    PEA: 'PEA',
    AV: 'Assurance Vie',
    PER: 'PER',
    CTO: 'Compte-Titres'
  }
  return translations[type] || type
}

// Translate debt type
function translateDebtType(type: string): string {
  const translations: Record<string, string> = {
    student_loan: 'Prêt étudiant',
    mortgage: 'Prêt immobilier',
    consumer: 'Crédit conso',
    other: 'Autre'
  }
  return translations[type] || type
}

export default function Dashboard({ worldState }: DashboardProps) {
  // Empty state
  if (!worldState) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="text-center text-slate-400">
          <div className="text-6xl mb-4">📊</div>
          <p>Ton profil apparaîtra ici</p>
          <p className="text-sm">Commence par décrire ta situation</p>
        </div>
      </div>
    )
  }

  const isPositive = worldState.total_patrimony >= 0

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h2 className="text-2xl font-bold text-white">Ton Profil</h2>
        <p className="text-slate-400">Mis à jour en temps réel</p>
      </div>

      {/* Main metric - Patrimony */}
      <div className="bg-slate-800 rounded-xl p-6">
        <p className="text-slate-400 text-sm mb-1">Patrimoine net</p>
        <p className={`text-4xl font-bold ${isPositive ? 'text-green-400' : 'text-red-400'}`}>
          {formatMoney(worldState.total_patrimony)}
        </p>
      </div>

      {/* Status */}
      <div className="bg-slate-800 rounded-xl p-4">
        <p className="text-slate-400 text-sm mb-1">Statut</p>
        <p className="text-xl text-white">{translateStatus(worldState.employment_status)}</p>
      </div>

      {/* Envelopes */}
      {worldState.envelopes.length > 0 && (
        <div className="bg-slate-800 rounded-xl p-4">
          <p className="text-slate-400 text-sm mb-3">Placements</p>
          <div className="space-y-3">
            {worldState.envelopes.map((envelope, index) => (
              <div key={index} className="flex justify-between items-center">
                <div>
                  <p className="text-white font-medium">
                    {translateEnvelopeType(envelope.type)}
                  </p>
                  <p className="text-slate-400 text-sm">{envelope.broker}</p>
                </div>
                <p className="text-green-400 font-semibold">
                  {formatMoney(envelope.value)}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Debts */}
      {worldState.debts.length > 0 && (
        <div className="bg-slate-800 rounded-xl p-4">
          <p className="text-slate-400 text-sm mb-3">Dettes</p>
          <div className="space-y-3">
            {worldState.debts.map((debt, index) => (
              <div key={index} className="flex justify-between items-center">
                <p className="text-white font-medium">
                  {translateDebtType(debt.type)}
                </p>
                <p className="text-red-400 font-semibold">
                  -{formatMoney(debt.remaining)}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Summary */}
      <div className="bg-slate-800 rounded-xl p-4">
        <p className="text-slate-400 text-sm mb-3">Résumé</p>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <p className="text-slate-400 text-sm">Capital liquide</p>
            <p className="text-white font-semibold">{formatMoney(worldState.capital)}</p>
          </div>
          <div>
            <p className="text-slate-400 text-sm">Placements</p>
            <p className="text-white font-semibold">{worldState.envelopes_count}</p>
          </div>
          <div>
            <p className="text-slate-400 text-sm">Dettes</p>
            <p className="text-white font-semibold">{worldState.debts_count}</p>
          </div>
        </div>
      </div>
    </div>
  )
}

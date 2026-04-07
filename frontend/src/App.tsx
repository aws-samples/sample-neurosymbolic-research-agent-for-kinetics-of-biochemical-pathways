import './App.css'
import { useRunStream } from './hooks/useRunStream'
import { QuestionInput } from './components/QuestionInput'
import { EventPanel } from './components/EventPanel'
import { ReportPanel } from './components/ReportPanel'

function App() {
  const { events, status, report, error, startRun } = useRunStream()

  const isConnectionLost = status === 'error' && error?.includes('Connection lost')

  return (
    <div className="app">
      {isConnectionLost && (
        <div className="connection-lost-banner" role="alert">
          Connection lost. Please try again.
        </div>
      )}

      <div className="app-input">
        <QuestionInput onSubmit={startRun} disabled={status === 'running'} />
      </div>

      <div className="app-events">
        <EventPanel events={events} status={status} />
      </div>

      {(report || (status === 'error' && error)) && (
        <div className="app-report">
          <ReportPanel report={report} error={error} status={status} />
        </div>
      )}
    </div>
  )
}

export default App

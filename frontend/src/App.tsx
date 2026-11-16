import { useState, useEffect, useCallback, useRef } from 'react'
import './App.css'
import { useRunStream } from './hooks/useRunStream'
import { QuestionInput } from './components/QuestionInput'
import { EventPanel } from './components/EventPanel'
import { ReportPanel } from './components/ReportPanel'
import { DragDivider } from './components/DragDivider'

const MIN_HEIGHT = 60

function App() {
  const { events, status, report, error, startRun } = useRunStream()
  const containerRef = useRef<HTMLDivElement>(null)

  // The panels are sized from the container's height, which is only known once
  // it has been laid out. Render again when it first is, and whenever it
  // changes, so the panels fill the container instead of the 800px default.
  const [, setLayoutVersion] = useState(0)
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const observer = new ResizeObserver(() => setLayoutVersion((n) => n + 1))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const [topPx, setTopPx] = useState<number | null>(null)
  const [midPx, setMidPx] = useState<number | null>(null)

  const getContainerHeight = () => containerRef.current?.clientHeight ?? 800
  const dividerTotal = 16 // two 8px dividers

  const getDefaults = () => {
    const h = getContainerHeight() - dividerTotal
    return { top: h * 0.15, mid: h * 0.45 }
  }

  const getTop = () => topPx ?? getDefaults().top
  const getMid = () => midPx ?? getDefaults().mid
  const getBot = () => {
    const h = getContainerHeight() - dividerTotal
    return h - getTop() - getMid()
  }

  const clamp = (top: number, mid: number): [number, number] => {
    const h = getContainerHeight() - dividerTotal
    let t = Math.max(MIN_HEIGHT, Math.min(top, h - 2 * MIN_HEIGHT))
    let m = Math.max(MIN_HEIGHT, Math.min(mid, h - t - MIN_HEIGHT))
    return [t, m]
  }

  const onDragTop = useCallback((deltaY: number) => {
    const curTop = topPxRef.current ?? getDefaults().top
    const curMid = midPxRef.current ?? getDefaults().mid
    const [t, m] = clamp(curTop + deltaY, curMid - deltaY)
    setTopPx(t)
    setMidPx(m)
    topPxRef.current = t
    midPxRef.current = m
  }, [])

  const onDragBottom = useCallback((deltaY: number) => {
    const curTop = topPxRef.current ?? getDefaults().top
    const curMid = midPxRef.current ?? getDefaults().mid
    const [t, m] = clamp(curTop, curMid + deltaY)
    setTopPx(t)
    setMidPx(m)
    topPxRef.current = t
    midPxRef.current = m
  }, [])

  // Refs to track current pixel values for drag callbacks
  const topPxRef = useRef<number | null>(null)
  const midPxRef = useRef<number | null>(null)
  topPxRef.current = topPx
  midPxRef.current = midPx

  const isConnectionLost = status === 'error' && error?.includes('Connection lost')

  return (
    <div className="app-shell">
      <header className="app-banner">
        Using a world model to generate grounded answers about pathway kinetics
      </header>
      <div className="app" ref={containerRef}>
        {isConnectionLost && (
          <div className="connection-lost-banner" role="alert">
            Connection lost. Please try again.
          </div>
        )}

        <div className="panel" style={{ height: `${getTop()}px`, flexShrink: 0, flexGrow: 0 }}>
          <QuestionInput onSubmit={startRun} disabled={status === 'running'} />
        </div>

        <DragDivider onDrag={onDragTop} />

        <div className="panel" style={{ height: `${getMid()}px`, flexShrink: 0, flexGrow: 0 }}>
          <EventPanel events={events} status={status} />
        </div>

        <DragDivider onDrag={onDragBottom} />

        <div className="panel" style={{ height: `${getBot()}px`, flexShrink: 0, flexGrow: 0 }}>
          <ReportPanel report={report} error={error} status={status} />
        </div>
      </div>
    </div>
  )
}

export default App

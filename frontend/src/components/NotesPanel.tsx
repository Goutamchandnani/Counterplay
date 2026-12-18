import { Sparkles } from 'lucide-react'

interface NotesPanelProps {
  notes?: string | null
}

export function NotesPanel({ notes }: NotesPanelProps) {
  if (!notes?.trim()) return null

  return (
    <section className="panel notes-panel" aria-labelledby="notes-title">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">COMPUTED DATA SUMMARY</span>
          <h2 id="notes-title">AI notes</h2>
        </div>
        <Sparkles size={18} aria-hidden="true" />
      </div>
      <p>{notes}</p>
    </section>
  )
}
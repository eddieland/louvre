import { EditInspector } from '@/components/edit-inspector'
import { EditTray } from '@/components/edit-tray'
import type { Present } from '@/lib/api'
import type { PanelProps } from '@/lib/editing'
import { count } from '@/lib/format'
import type { Held } from '@/lib/held'

/** The margin while the reader edits: what is selected, their changes, and who has the last they sent. */
export function EditPanel({
    panel,
    present,
    held,
}: {
    panel: PanelProps
    present: readonly Present[]
    held: Held | null
}) {
    const waiting = present.filter((p) => p.activity === 'waiting').map((p) => p.author.display_name)
    return (
        <div className="edit-panel">
            <EditInspector
                picked={panel.picked}
                restyled={panel.restyled}
                onAction={panel.onAction}
                onReset={panel.onReset}
            />
            <EditTray {...panel} waiting={waiting} />
            {held ? <HeldLine held={held} /> : null}
        </div>
    )
}

/** Where the changes the reader sent stand: Seen, Working, Done, and who has them, said as it changes. */
export function HeldLine({ held, changes, onOpen }: { held: Held; changes?: number; onOpen?: () => void }) {
    return (
        <div className="edit-held" data-done={held.done ? '' : undefined}>
            {changes === undefined ? null : <span>Your {count(changes, 'change')}</span>}
            <span className="receipt" aria-hidden="true">
                {held.steps.map((s) => (
                    <span key={s.label} title={s.said} data-reached={s.reached ? '' : undefined}>
                        {s.label}
                    </span>
                ))}
            </span>
            <output>{held.said}</output>
            {onOpen ? (
                <button type="button" className="action" onClick={onOpen}>
                    Open the thread
                </button>
            ) : null}
        </div>
    )
}

import { useState } from 'react'

import { MAX_OPS } from '@/bridge/edits'
import { EditButton } from '@/components/edit-button'
import { FULL, lineOf, MAX_NOTE, unseenIn } from '@/lib/edits'
import type { Change, Part, Tray } from '@/lib/edits'
import { useKeptFocus } from '@/lib/focus'
import { count } from '@/lib/format'

/** Where sending the tray stands. */
export type Sending =
    /** Not sent, or changed since. */
    | { state: 'idle' }
    /** On its way: the tray is held as it was sent until it is known to have arrived. */
    | { state: 'sending' }
    /** It did not arrive, and why, or, `unsure`, may have. */
    | { state: 'failed'; why: string; unsure?: boolean }
    /** It arrived. */
    | { state: 'sent'; changes: number }

/** The tray as the page shows it, and what the reader can do with it. */
export interface EditTrayProps {
    /** The changes, and whether there is anything to undo or redo. */
    tray: Tray
    /** The note to send with them. */
    note: string
    /** The names of the agents waiting for what the reader says of this page now. */
    waiting: readonly string[]
    /** Where sending stands. */
    sending: Sending
    /** How many of the changes sent the reader has since put back on the page. */
    withdrawn?: number
    /** How many the reader has put back of those last sent, whose sending was never answered. */
    doubted?: number
    /** What just changed, for a screen reader: the last `said` that was not empty. */
    said: string
    /** The note was written in. */
    onNote: (note: string) => void
    /** Put one change back. */
    onPutBack: (id: string) => void
    /** Take back the newest step. */
    onUndo: () => void
    /** Do the last undone step again. */
    onRedo: () => void
    /** Put every change back. */
    onDiscard: () => void
    /** Send the changes and the note. */
    onSend: () => void
}

/** The most characters of a passage that is shown whole: past it, four lines and "Show all". */
const LONG = 160
/** The most characters of the element's own words sure to fit their one line in the margin: past it, "Show all". */
const LINE = 40

/**
 * The reader's changes to the page, not yet sent: each as a comparison notes one, with "Put back", then undo, a note,
 * and the one filled button, which sends them all to the page's agent.
 */
export function EditTray(props: EditTrayProps) {
    const { tray, note, waiting, sending, said, withdrawn = 0, doubted = 0 } = props
    const { ref, onFocus, onBlur } = useKeptFocus()
    const busy = sending.state === 'sending'
    const { changes } = tray
    return (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- only to know where the focus is
        <section
            ref={ref}
            className="edits edit-tray"
            aria-label="Your changes"
            tabIndex={-1}
            onFocus={onFocus}
            onBlur={onBlur}
        >
            <span className="change-kind">
                Your changes{changes.length > 0 ? <span className="edit-count"> {changes.length}</span> : null}
            </span>
            <output className="edit-sent">
                {sending.state === 'sent' ? `${count(sending.changes, 'change')} sent to the agent.` : ''}
            </output>
            {/* Nothing sent can be taken back from here: the agent has it, and hears of it as it hears of anything. */}
            <output className="edit-hint edit-withdrawn">
                {sending.state === 'sent' && withdrawn === 0 ? 'To take one back, reply on the thread.' : ''}
                {withdrawn > 0
                    ? `You put back ${count(withdrawn, 'change')} the agent still has. Say so in a reply on the thread.`
                    : ''}
            </output>
            {doubted > 0 && !busy ? (
                <p className="edit-hint edit-doubted">
                    You put back {count(doubted, 'change')} sent before with no answer. The agent may have{' '}
                    {doubted === 1 ? 'it' : 'them'}, so your next send repeats {doubted === 1 ? 'it' : 'them'}.
                </p>
            ) : null}
            {/* Written after they were first sent, it did not go with them, and there is no more to send it with. */}
            {changes.length === 0 && sending.state === 'sent' && note.trim() ? (
                <p className="edit-hint edit-note-left">
                    Your note was not sent with them: “{note.trim()}” Write it in a reply on the thread.
                </p>
            ) : null}
            {changes.length === 0 && sending.state !== 'sent' ? (
                <p className="edit-hint">What you change on the page is kept here until you send it.</p>
            ) : null}
            {changes.length > 0 ? (
                <ol className="edit-list">
                    {changes.map((change) => (
                        <ChangeRow
                            key={change.id}
                            change={change}
                            missed={tray.missed.includes(change.id)}
                            busy={busy}
                            onPutBack={() => props.onPutBack(change.id)}
                        />
                    ))}
                </ol>
            ) : null}
            {changes.length >= MAX_OPS ? <p className="edit-hint text-accent">{FULL}</p> : null}
            {changes.length > 0 || tray.past.length > 0 || tray.future.length > 0 ? (
                <div className="actions">
                    <EditButton off={busy || tray.past.length === 0} onClick={props.onUndo}>
                        Undo
                    </EditButton>
                    <EditButton off={busy || tray.future.length === 0} onClick={props.onRedo}>
                        Redo
                    </EditButton>
                    <EditButton off={busy || changes.length === 0} onClick={props.onDiscard}>
                        Discard all
                    </EditButton>
                </div>
            ) : null}
            {changes.length > 0 ? (
                <Send note={note} waiting={waiting} sending={sending} onNote={props.onNote} onSend={props.onSend} />
            ) : null}
            <output className="sr-only">{said}</output>
        </section>
    )
}

/** One change: what was done to what, the words it took away struck through, and those it put in underlined. */
function ChangeRow(props: { change: Change; missed: boolean; busy: boolean; onPutBack: () => void }) {
    const { change, missed, busy, onPutBack } = props
    const [whole, setWhole] = useState(false)
    const { label, words, parts, said } = lineOf(change.op)
    const long = words.length > LINE || parts.some(({ was, now }) => was.length > LONG || now.length > LONG)
    return (
        <li className="edit" data-op={change.op.op}>
            <div className="edit-head">
                <span className="change-kind">{label}</span>
                <EditButton row off={busy} label={`Put back: ${said}`} onClick={onPutBack}>
                    Put back
                </EditButton>
            </div>
            {words ? (
                <span className="edit-words" data-whole={whole ? '' : undefined}>
                    {words}
                </span>
            ) : null}
            {parts.map((part) => (
                <PartLine key={part.name} part={part} cut={long && !whole} />
            ))}
            {long ? (
                <button type="button" className="action" aria-expanded={whole} onClick={() => setWhole(!whole)}>
                    {whole ? 'Show less' : 'Show all'}
                </button>
            ) : null}
            {unseenIn(change.op) ? (
                <span className="edit-missed">The page’s own words here hold characters that do not show.</span>
            ) : null}
            {missed ? (
                <span className="edit-missed">Not found on the page as it is now. It is sent all the same.</span>
            ) : null}
        </li>
    )
}

function PartLine({ part: { name, was, now }, cut }: { part: Part; cut: boolean }) {
    const clamp = cut ? ' clamp' : ''
    return (
        <span className={name ? 'edit-part edit-value' : 'edit-part'}>
            {name ? <span className="edit-name">{name}</span> : null}
            {was ? (
                <del className={`gone-quote${clamp}`}>
                    <span className="sr-only">Was </span>
                    {was}
                </del>
            ) : null}
            {now ? (
                <ins className={`change-added${clamp}`}>
                    {was ? <span className="sr-only">Now </span> : null}
                    {now}
                </ins>
            ) : null}
        </span>
    )
}

/** The note, who the changes go to, and the button that sends them. */
function Send(props: {
    note: string
    waiting: readonly string[]
    sending: Sending
    onNote: (note: string) => void
    onSend: () => void
}) {
    const { note, waiting, sending, onNote, onSend } = props
    const busy = sending.state === 'sending'
    return (
        <form
            className="composer edit-send"
            onSubmit={(event) => {
                event.preventDefault()
                if (!busy) {
                    onSend()
                }
            }}
        >
            <textarea
                rows={1}
                value={note}
                placeholder="Add a note, if you like"
                aria-label="A note to send with your changes"
                maxLength={MAX_NOTE}
                readOnly={busy}
                onChange={(event) => onNote(event.target.value)}
                onKeyDown={(event) => {
                    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
                        event.preventDefault()
                        event.currentTarget.form?.requestSubmit()
                    }
                }}
            />
            <p className="edit-to">
                {waiting.length > 0 ? (
                    <>
                        <span className="presence-dot" aria-hidden="true" />
                        <span className="who">{waiting.join(' and ')}</span> {waiting.length === 1 ? 'is' : 'are'}{' '}
                        waiting for this.
                    </>
                ) : (
                    'No agent is waiting now. One finds this when it next looks.'
                )}
            </p>
            {sending.state === 'failed' ? (
                <p role="alert" className="edit-hint text-accent">
                    {sending.unsure === true ? 'They may not have arrived' : 'Not sent'}: {sending.why}{' '}
                    {sending.unsure === true ? 'It is safe to send again: the agent gets them once. ' : ''}
                    Your changes are still here.
                </p>
            ) : null}
            <button type="submit" className="button" aria-disabled={busy || undefined}>
                {busy ? 'Sending…' : 'Send to the agent'}
            </button>
        </form>
    )
}

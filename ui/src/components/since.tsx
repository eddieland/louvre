import type { Version } from '@/lib/api'
import { count, roman } from '@/lib/format'

/** How many versions' notes the line shows; those before them open from it. */
const NOTES = 3

/** What came since the reader last read an artifact, and the way to see it. */
export interface SinceLineProps {
    /** The newest version they had read. */
    read: number
    /** The versions since, oldest first. */
    versions: readonly Version[]
    /** Mark what changed since, and go to the first of it. */
    onShow: () => void
}

/**
 * What came since the reader was here (ui/DESIGN.md, "Since you were here"): how many versions, what the agent said of
 * each, the newest first, and the one act that marks the changes. It only offers: they may have come to read.
 */
export function SinceLine({ read, versions, onShow }: SinceLineProps) {
    return (
        <section className="since" aria-label="Since you were here">
            <p>
                {count(versions.length, 'version')} since you were here, at version {roman(read)}.{' '}
                <button type="button" className="action action-primary" onClick={onShow}>
                    Show what changed
                </button>
            </p>
            <VersionNotes versions={versions} />
        </section>
    )
}

/** What the agent said of each version that carries a note, the newest first, those past a few behind how many. */
export function VersionNotes({ versions }: { versions: readonly Version[] }) {
    const noted = versions.filter((v) => v.note).toReversed()
    const earlier = noted.slice(NOTES)
    return (
        <>
            <Notes versions={noted.slice(0, NOTES)} />
            {earlier.length > 0 ? (
                <details>
                    <summary>{count(earlier.length, 'earlier note')}</summary>
                    <Notes versions={earlier} />
                </details>
            ) : null}
        </>
    )
}

function Notes({ versions }: { versions: readonly Version[] }) {
    return versions.length === 0 ? null : (
        <ul className="version-notes">
            {versions.map((v) => (
                <li key={v.n}>
                    <span className="since-n">{roman(v.n)}</span> <span className="since-note">{v.note}</span>
                </li>
            ))}
        </ul>
    )
}

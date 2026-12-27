import { Link } from '@tanstack/react-router'
import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

import { Notice } from '@/components/notice'
import { ApiError, useRestore } from '@/lib/api'
import type { ArchivedArtifact, SelectionArchived } from '@/lib/api'
import { count, moment } from '@/lib/format'
import { usePageTitle } from '@/lib/title'

/** Who put this page away and when, on its link and in the archive. */
export function ArchivedBy({ artifact }: { artifact: ArchivedArtifact }) {
    const { archived_by: author, archived_at: at } = artifact
    return (
        <span>
            Archived by {author.display_name}
            {author.kind === 'agent' ? ' (Agent)' : ''}{' '}
            <time dateTime={at} title={new Date(at).toLocaleString()}>
                {moment(at)}
            </time>
        </span>
    )
}

/** The way back from an archived link, keeping the URL and its version, board, decision or thread. */
export function ArchivedLink({
    artifact,
    receipt,
    children,
}: {
    children: ReactNode
    artifact: ArchivedArtifact
    receipt: SelectionArchived | undefined
}) {
    usePageTitle('Archived')
    const restore = useRestore()
    // The list gives milliseconds. Keep the precise receipt for the server to check at Undo.
    const undo =
        receipt?.artifact_ids.includes(artifact.id) &&
        new Date(receipt.archived_at).toISOString() === artifact.archived_at
    const action = useRef<HTMLButtonElement>(null)
    useEffect(() => {
        if (undo) {
            action.current?.focus()
        }
    }, [undo])
    return (
        <main>
            <Notice title="This artifact is archived">
                <p className="text-ink">{artifact.title}</p>
                <p className="font-ui text-sm">
                    <ArchivedBy artifact={artifact} />
                </p>
                <p>
                    Its versions, comments and decisions are safe. Restore it to open this link and put it back on its
                    boards.
                </p>
                {children}
                <div className="flex flex-wrap items-center gap-5 font-ui text-sm">
                    <button
                        type="button"
                        ref={action}
                        className="button"
                        disabled={restore.isPending}
                        onClick={() => restore.mutate(undo && receipt ? receipt : artifact.id)}
                    >
                        {undo ? 'Undo' : 'Restore'}
                    </button>
                    <Link className="link" to="/archived">
                        Archived
                    </Link>
                    <Link className="link" to="/">
                        Every artifact
                    </Link>
                </div>
                {restore.error ? <ArchiveError error={restore.error} /> : null}
            </Notice>
        </main>
    )
}

/** Undo stays in reach by keyboard until dismissed, even after archiving the last entry. */
export function UndoArchive({
    receipt,
    dismiss,
    restored,
}: {
    receipt: SelectionArchived
    dismiss: () => void
    restored: () => void
}) {
    const restore = useRestore()
    const size = receipt.artifact_ids.length
    const undo = useRef<HTMLButtonElement>(null)
    useEffect(() => {
        undo.current?.focus({ preventScroll: true })
    }, [])
    return (
        <div className="toast">
            <output>{count(size, 'artifact')} archived.</output>
            <button
                type="button"
                className="action action-primary min-h-9"
                ref={undo}
                disabled={restore.isPending}
                onClick={() => restore.mutate(receipt, { onSuccess: restored })}
            >
                {size === 1 ? 'Undo' : size === 2 ? 'Undo both' : `Undo all ${String(size)}`}
            </button>
            <Link className="link" to="/archived">
                {size > 1 ? 'Restore one' : 'Archived'}
            </Link>
            <button type="button" className="action min-h-9" onClick={dismiss}>
                Dismiss
            </button>
            {restore.error ? <ArchiveError error={restore.error} /> : null}
        </div>
    )
}

/** A stale selection, a refusal, or a connection lost. */
export function ArchiveError({ error }: { error: Error }) {
    return (
        <p role="alert" className="font-ui text-sm text-accent">
            {error instanceof ApiError ? error.message : 'Check the archive before trying again.'}
        </p>
    )
}

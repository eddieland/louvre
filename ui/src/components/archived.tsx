import { Link } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode, Ref } from 'react'

import { Notice } from '@/components/notice'
import { ApiError, useArchive, useRestore } from '@/lib/api'
import type { ArchivedEntry, Listed, ListedBoard, SelectionArchived } from '@/lib/api'
import { restoring, selectedCount, selection } from '@/lib/archive'
import type { useSelection } from '@/lib/archive'
import { moment } from '@/lib/format'
import { usePageTitle } from '@/lib/title'

/** The same keys and actions above the active and archived lists. */
export function SelectionBar({
    choices,
    selectAll,
    pending,
    act,
    action,
    children,
}: {
    choices: ReturnType<typeof useSelection>
    selectAll: Ref<HTMLButtonElement>
    pending: boolean
    act: () => void
    action: 'Archive' | 'Restore'
    children?: ReactNode
}) {
    const { selected } = choices
    return (
        <div className="sticky top-0 z-10 mt-3 flex flex-wrap items-center gap-x-5 bg-wall font-ui text-sm">
            <button
                type="button"
                ref={selectAll}
                className="action min-h-11"
                disabled={pending}
                onClick={selected.length > 0 ? choices.clear : choices.selectAll}
            >
                {selected.length > 0 ? 'Clear selection' : 'Select all shown'}
            </button>
            <button
                type="button"
                className="action action-primary min-h-11"
                disabled={selected.length === 0 || pending}
                onClick={act}
            >
                {action} {selected.length > 0 ? selectedCount(selection(selected)) : 'selected'}
            </button>
            {children}
        </div>
    )
}

/** A wide touch target beside the entry, separate from the link that opens it. */
export function Choose({
    entry,
    choices,
    pending,
}: {
    entry: Listed | ListedBoard | ArchivedEntry
    choices: ReturnType<typeof useSelection>
    pending: boolean
}) {
    return (
        <label className="-ml-4 flex min-h-11 cursor-pointer items-center self-stretch px-4">
            <input
                type="checkbox"
                className="size-4 cursor-pointer accent-accent"
                aria-label={`Select ${'frames' in entry ? 'board ' : ''}${entry.title}`}
                checked={choices.checked(entry)}
                disabled={pending}
                onChange={() => choices.change(entry)}
            />
        </label>
    )
}

/** Who put this entry away and when, on its link and in the archive. */
export function ArchivedBy({ entry }: { entry: ArchivedEntry }) {
    const { archived_by: author, archived_at: at } = entry
    return (
        <span>
            Archived by {author.display_name}
            {author.kind === 'agent' ? ' (Agent)' : ''} <When at={at} />
        </span>
    )
}

function When({ at }: { at: string }) {
    return (
        <time dateTime={at} title={new Date(at).toLocaleString()}>
            {moment(at)}
        </time>
    )
}

/** Archive from the board toolbar or the foot of a page. Put the focus on the safe choice. */
export function ArchiveOne({
    kind,
    id,
    archive,
    restore,
}: {
    kind: 'board' | 'artifact'
    id: string
    archive: ReturnType<typeof useArchive>
    restore: ReturnType<typeof useRestore>
}) {
    const board = kind === 'board'
    const [asking, ask] = useState<boolean>()
    const picked = board ? { artifact_ids: [], board_ids: [id] } : { artifact_ids: [id], board_ids: [] }
    const trigger = useRef<HTMLButtonElement>(null)
    const keep = useRef<HTMLButtonElement>(null)
    useEffect(() => {
        if (asking === true) {
            keep.current?.focus()
        } else if (asking === false) {
            trigger.current?.focus()
        }
    }, [asking])
    return (
        <>
            {board || !asking ? (
                <button
                    type="button"
                    ref={trigger}
                    aria-label={`Archive this ${kind}`}
                    aria-expanded={asking ?? false}
                    className={board ? 'action ml-auto min-h-11 px-2' : 'action min-h-11'}
                    onClick={() => ask(!asking)}
                    disabled={archive.isPending}
                >
                    {board ? (
                        <>
                            Archive<span className="long"> this board</span>
                        </>
                    ) : (
                        'Archive this artifact'
                    )}
                </button>
            ) : null}
            {asking ? (
                <div className={board ? 'toast text-ink' : 'flex flex-wrap items-center gap-x-5 font-ui text-sm'}>
                    <p>
                        {board
                            ? 'Archive this board for everyone? Its pages stay where they are.'
                            : 'Archive for everyone? You can undo this or restore it later from Archived.'}
                    </p>
                    <button
                        type="button"
                        className="action action-primary min-h-11"
                        disabled={archive.isPending}
                        onClick={() => archive.mutate(picked, { onSuccess: restore.reset })}
                    >
                        Archive
                    </button>
                    <button
                        type="button"
                        ref={keep}
                        className="action min-h-11"
                        disabled={archive.isPending}
                        onClick={() => ask(false)}
                    >
                        Keep it
                    </button>
                    {archive.error ? <ArchiveError error={archive.error} /> : null}
                </div>
            ) : board && restore.data && 'archived_times' in restore.variables ? (
                <div className="toast text-ink">
                    <Restored restore={restore} done={() => trigger.current?.focus()} />
                </div>
            ) : null}
        </>
    )
}

/** The way back from an archived link, keeping the URL and its version, board, decision or thread. */
export function ArchivedLink({
    entry,
    receipt,
    restore,
    children,
}: {
    children?: ReactNode
    entry: ArchivedEntry
    receipt: SelectionArchived | undefined
    restore: ReturnType<typeof useRestore>
}) {
    usePageTitle('Archived')
    const board = 'frames' in entry
    // An intervening restore and archive, even in the same millisecond, is a new decision.
    const undo =
        receipt?.archived_at === entry.archived_at &&
        (board ? receipt.board_ids : receipt.artifact_ids).includes(entry.id)
    const action = useRef<HTMLButtonElement>(null)
    useEffect(() => {
        if (undo) {
            action.current?.focus()
        }
    }, [undo])
    return (
        <main>
            <Notice title={board ? 'This board is archived' : 'This artifact is archived'}>
                <p className="wrap-anywhere text-ink">{entry.title}</p>
                <p className="wrap-anywhere font-ui text-sm">
                    <ArchivedBy entry={entry} />
                </p>
                {board ? (
                    <p>
                        Restore this board to see its layout again. Archived pages stay hidden until restored
                        separately.
                    </p>
                ) : (
                    <p>
                        Its versions, comments and decisions are safe. Restore it to open this link and put it back on
                        its boards.
                    </p>
                )}
                {children}
                <div className="flex flex-wrap items-center gap-5 font-ui text-sm">
                    <button
                        type="button"
                        ref={action}
                        className="button"
                        disabled={restore.isPending}
                        onClick={() => restore.mutate(undo ? receipt : restoring([entry]))}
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
    const size = receipt.artifact_ids.length + receipt.board_ids.length
    const undo = useRef<HTMLButtonElement>(null)
    useEffect(() => {
        undo.current?.focus({ preventScroll: true })
    }, [])
    return (
        <div className="toast">
            <output>{selectedCount(receipt)} archived.</output>
            <button
                type="button"
                className="action action-primary min-h-11"
                ref={undo}
                disabled={restore.isPending}
                onClick={() => restore.mutate(receipt, { onSuccess: restored })}
            >
                {undoLabel(size)}
            </button>
            <Link className="link py-3" to="/archived">
                {size > 1 ? 'Restore one' : 'Archived'}
            </Link>
            <button type="button" className="action min-h-11" onClick={dismiss} disabled={restore.isPending}>
                Dismiss
            </button>
            {restore.error ? <ArchiveError error={restore.error} /> : null}
        </div>
    )
}

/** Restoring runs in the other direction. Offer one Undo, and a link when restoring one entry from the list. */
export function Restored({
    restore,
    entry,
    done,
}: {
    restore: ReturnType<typeof useRestore>
    entry?: ArchivedEntry
    done?: () => void
}) {
    const archive = useArchive()
    const link = useRef<HTMLAnchorElement>(null)
    const undo = useRef<HTMLButtonElement>(null)
    const receipt = restore.data && 'archived_times' in restore.variables ? restore.data : undefined
    useEffect(() => {
        if (receipt) {
            const action = link.current ?? undo.current
            action?.focus()
        }
    }, [receipt])
    if (!receipt) {
        return null
    }
    const size = receipt.artifact_ids.length + receipt.board_ids.length
    const finish = () => {
        restore.reset()
        done?.()
    }
    return (
        <div className="mx-auto flex w-full max-w-295 flex-wrap items-center gap-x-4 font-ui text-sm">
            <output className="min-w-0 wrap-anywhere">
                Restored {entry ? <EntryLink entry={entry} ref={link} className="link" /> : selectedCount(receipt)}{' '}
                <span className="text-muted">
                    by {receipt.restored_by.display_name} <When at={receipt.restored_at} />.
                </span>
            </output>
            <div className="flex gap-4">
                <button
                    type="button"
                    ref={undo}
                    className="action action-primary min-h-11"
                    disabled={archive.isPending}
                    onClick={() => archive.mutate(receipt, { onSuccess: finish })}
                >
                    {undoLabel(size)}
                </button>
                <button type="button" className="action min-h-11" onClick={finish} disabled={archive.isPending}>
                    Dismiss
                </button>
            </div>
            {archive.error ? <ArchiveError error={archive.error} /> : null}
        </div>
    )
}

function undoLabel(size: number) {
    return size === 1 ? 'Undo' : size === 2 ? 'Undo both' : `Undo all ${String(size)}`
}

/** The permanent link, whether the entry is still archived or just restored. */
export function EntryLink({
    entry,
    className,
    ref,
}: {
    entry: ArchivedEntry
    className: string
    ref?: Ref<HTMLAnchorElement>
}) {
    return 'frames' in entry ? (
        <Link ref={ref} to="/b/$boardId" params={{ boardId: entry.id }} className={className}>
            {entry.title}
        </Link>
    ) : (
        <Link ref={ref} to="/a/$artifactId" params={{ artifactId: entry.id }} className={className}>
            {entry.title}
        </Link>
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

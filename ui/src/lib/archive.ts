// A selection stays with what the reader picked, even when lists change underneath it.

import { useState } from 'react'

import type { ArchivedEntry, ArchiveSelection, Listed, ListedBoard } from '@/lib/api'
import { count } from '@/lib/format'

type Entry = Listed | ListedBoard | ArchivedEntry

/** Select only entries still shown and still ours, keeping each archive separate even on the same page. */
export function useSelection<T extends Entry>(entries: readonly T[]) {
    const [picked, pick] = useState<string[]>([])
    const chosen = new Set(picked)
    const checked = (entry: Entry) => chosen.has(key(entry))
    const selected = entries.filter((entry) => checked(entry))
    return {
        checked,
        selected,
        change: (entry: Entry) => {
            const id = key(entry)
            pick(checked(entry) ? picked.filter((item) => item !== id) : [...picked, id])
        },
        selectAll: () => pick(entries.map((entry) => key(entry))),
        clear: () => pick([]),
    }
}

function key(entry: Entry) {
    return 'archived_at' in entry ? `${entry.id} ${entry.archived_at}` : entry.id
}

/** Split entries by kind for the one request that changes them together. */
export function selection(entries: readonly Entry[]): ArchiveSelection {
    return {
        artifact_ids: entries.filter((entry) => !('frames' in entry)).map((entry) => entry.id),
        board_ids: entries.filter((entry) => 'frames' in entry).map((entry) => entry.id),
    }
}

/** Send the exact archive time for each entry. Two can have the same title, or a newer archive by now. */
export function restoring(entries: readonly ArchivedEntry[]) {
    return {
        ...selection(entries),
        archived_times: Object.fromEntries(entries.map((entry) => [entry.id, entry.archived_at])),
    }
}

/** A short count for a button, including a mixed selection on a phone. */
export function selectedCount({ artifact_ids: pages, board_ids: boards }: ArchiveSelection) {
    if (pages.length === 0) {
        return count(boards.length, 'board')
    }
    return boards.length === 0 ? count(pages.length, 'artifact') : count(pages.length + boards.length, 'item')
}

import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { useRef, useState } from 'react'

import { ArchivedBy, ArchiveError, Choose, EntryLink, Restored, SelectionBar } from '@/components/archived'
import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { SignIn } from '@/components/sign-in'
import { Footer } from '@/components/site'
import { archivedQuery, sessionQuery, useRestore } from '@/lib/api'
import type { ArchivedEntry } from '@/lib/api'
import { restoring, useSelection } from '@/lib/archive'
import { count, provenance } from '@/lib/format'
import { usePageTitle } from '@/lib/title'

/** The owner's archived artifacts and boards, latest archived first, each with its way back. */
export const Route = createFileRoute('/archived')({ component: Archived })

function Archived() {
    const session = useQuery(sessionQuery)
    const account = session.data?.account
    const list = useQuery({ ...archivedQuery, enabled: Boolean(account) })
    // Fixed-width UTC timestamps retain the order of two changes in the same millisecond.
    const entries = list.data
        ? [...list.data.artifacts, ...list.data.boards].toSorted((a, b) => b.archived_at.localeCompare(a.archived_at))
        : []
    const choices = useSelection(entries)
    const selectAll = useRef<HTMLButtonElement>(null)
    const restore = useRestore()
    const [back, setBack] = useState<ArchivedEntry>()
    const bringBack = (picked: ArchivedEntry[]) => {
        restore.mutate(restoring(picked), {
            onSuccess: () => {
                setBack(picked.length === 1 ? picked[0] : undefined)
                choices.clear()
            },
        })
    }
    usePageTitle('Archived')
    return (
        <>
            <Header />
            <main>{body()}</main>
            <Footer />
        </>
    )

    function body() {
        if (session.isPending) {
            return null
        }
        if (!account) {
            return (
                <Notice title="Sign in to see your archive">
                    <SignIn />
                </Notice>
            )
        }
        return (
            <section className="catalogue" aria-labelledby="archived-title">
                <div className="inbox-head">
                    <h1 id="archived-title" className="title">
                        Archived
                    </h1>
                    <Link to="/" className="link font-ui text-sm">
                        Every artifact
                    </Link>
                </div>
                <p className="mt-3 max-w-prose font-ui text-sm text-muted">
                    Restore a page with its versions, comments and decisions. Restoring a board brings back its layout.
                    Select its archived pages too if you want them back.
                </p>
                <div className="mt-4 border-t border-rule pt-3 empty:hidden">
                    <Restored
                        key={restore.data?.restored_at}
                        restore={restore}
                        entry={back}
                        done={() => selectAll.current?.focus()}
                    />
                </div>
                {restore.error ? <ArchiveError error={restore.error} /> : null}
                {list.error ? <p role="alert">The archive did not load. Try again.</p> : null}
                {list.data && entries.length === 0 ? <p className="mt-6 text-muted">Nothing archived.</p> : null}
                {entries.length > 0 ? (
                    <>
                        <SelectionBar
                            choices={choices}
                            selectAll={selectAll}
                            pending={restore.isPending}
                            act={() => bringBack(choices.selected)}
                            action="Restore"
                        />
                        <ol className="border-t border-rule">
                            {entries.map((entry) => (
                                <li key={entry.id} className="entry-row">
                                    <div className="flex min-w-0 items-center">
                                        <Choose entry={entry} choices={choices} pending={restore.isPending} />
                                        <div className="min-w-0 wrap-anywhere">
                                            <EntryLink entry={entry} className="entry-title hover:text-accent" />
                                            <p className="entry-meta mt-1">
                                                {'frames' in entry ? <span className="text-ink">Board</span> : null}
                                                <span>{entry.namespace}</span>
                                                {provenance(entry.origin) ? (
                                                    <span>{provenance(entry.origin)}</span>
                                                ) : null}
                                                <span>
                                                    {'frames' in entry
                                                        ? count(entry.frames, 'frame')
                                                        : count(entry.latest_version, 'version')}
                                                </span>
                                            </p>
                                            <p className="mt-1 font-ui text-xs text-muted">
                                                <ArchivedBy entry={entry} />
                                            </p>
                                        </div>
                                    </div>
                                    <button
                                        type="button"
                                        className="action action-primary min-h-11 shrink-0"
                                        aria-label={`Restore ${'frames' in entry ? 'board ' : ''}${entry.title}`}
                                        onClick={() => bringBack([entry])}
                                        disabled={restore.isPending}
                                    >
                                        Restore
                                    </button>
                                </li>
                            ))}
                        </ol>
                    </>
                ) : null}
            </section>
        )
    }
}

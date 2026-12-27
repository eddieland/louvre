import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { ArchiveError, UndoArchive } from '@/components/archived'
import { Notice } from '@/components/notice'
import { OriginFilters } from '@/components/origins'
import { FoundLines, Marked, SearchField } from '@/components/search'
import {
    ApiError,
    boardsQuery,
    inboxQuery,
    isRefusal,
    listArtifacts,
    originsQuery,
    sessionQuery,
    useArchive,
} from '@/lib/api'
import type { Listed, ListedBoard } from '@/lib/api'
import { ago, count, provenance } from '@/lib/format'

/** How often a list with nothing in it is read again while it is shown, in milliseconds. */
const FIRST_POLL = 2000

/** What a catalogue lists, and what it says around the list. */
export interface CatalogueProps {
    /** The one namespace to list, or every one the reader reaches but the demo's. */
    namespace?: string
    /** The origin pairs every artifact listed holds, such as its ticket; the list is titled by them, without boards. */
    origin?: Record<string, string>
    /** The words every artifact listed holds, in its title, its words, or its comments; the list has no boards. */
    query?: string
    /** The list's title. */
    title: string
    /** Said above the boards and the list, such as what the demo is. */
    intro?: ReactNode
    /** Shown instead of the list when it holds nothing. */
    empty: ReactNode
    /** Said under the list. */
    after?: ReactNode
}

/** A list of artifacts, newest first, under the boards there are (ui/DESIGN.md, "Catalogue"). */
export function Catalogue({ namespace, origin, query, title, intro, empty, after }: CatalogueProps) {
    // Boards are neither filtered by origin nor searched: a filtered or searched list is the artifacts alone.
    const whole = origin === undefined && query === undefined
    const list = useInfiniteQuery({
        queryKey: ['artifacts', namespace ?? null, origin ?? null, query ?? null],
        queryFn: ({ pageParam }) => listArtifacts(pageParam, namespace, origin, query),
        initialPageParam: null as string | null,
        getNextPageParam: (last) => last.next_cursor,
        // The first page appears by itself, for whoever has just asked their agent for it.
        refetchInterval: ({ state }) =>
            whole && !isRefusal(state.error) && state.data?.pages.every((page) => page.artifacts.length === 0)
                ? FIRST_POLL
                : false,
    })
    const artifacts = list.data?.pages.flatMap((page) => page.artifacts) ?? []
    const archive = useArchive()
    const [picked, pick] = useState<string[]>([])
    const mine = artifacts.filter((item) => item.owned).map((item) => item.id)
    const selected = mine.filter((id) => picked.includes(id))
    const selectAll = useRef<HTMLButtonElement>(null)
    const returnFocus = useRef(false)
    useEffect(() => {
        if (!archive.data && mine.length > 0 && returnFocus.current && selectAll.current) {
            returnFocus.current = false
            selectAll.current.focus()
        }
    }, [archive.data, mine.length])
    const undo = archive.data ? (
        <UndoArchive
            key={archive.data.archived_at}
            receipt={archive.data}
            dismiss={archive.reset}
            restored={() => {
                returnFocus.current = true
                archive.reset()
            }}
        />
    ) : null
    const nothing = whole && list.isSuccess && artifacts.length === 0
    const client = useQueryClient()
    useEffect(() => {
        const refresh = () => {
            // The boards and filters that came with the first page are not in what was read before it.
            void client.invalidateQueries({ queryKey: ['boards'] })
            void client.invalidateQueries({ queryKey: ['origins'] })
        }
        return nothing ? refresh : undefined
    }, [nothing, client])
    const listedBoards = useQuery({ ...boardsQuery(namespace), enabled: whole }).data?.boards ?? []
    // A query turned off still answers with what it fetched before, as the whole list did before a search.
    const boards = whole ? listedBoards : []
    // The pairs the artifacts carry, such as each repository's, offered over the whole list as its filters.
    const origins = useQuery({ ...originsQuery(namespace), enabled: whole }).data?.origins ?? []
    // The artifacts with news for a signed-in reader (their inbox), marked in the list.
    const signedIn = Boolean(useQuery(sessionQuery).data?.account)
    const inbox = useQuery({ ...inboxQuery, enabled: signedIn }).data?.entries ?? []
    const news = new Set(inbox.map((entry) => entry.artifact.id))
    const from = origin === undefined ? null : provenance(origin)
    // What the list is filtered by, said under its title: the origin's pairs, then the words searched for.
    const filters = [
        ...Object.entries(origin ?? {}).map(([key, value]) => `${key} ${value}`),
        ...(query === undefined ? [] : [`holding “${query}”`]),
    ]
    const head = (
        <div className="catalogue-head">
            <h1 id="catalogue-title" className="title">
                {from === null ? title : `From ${from}`}
            </h1>
            <SearchField query={query} origin={origin} />
        </div>
    )
    if (list.error) {
        const said = list.error instanceof ApiError ? list.error.message : 'Try again in a moment.'
        // A search the server refused keeps its field, to search again.
        return query === undefined ? (
            <Notice title="The list did not load">
                <p>{said}</p>
            </Notice>
        ) : (
            <section className="catalogue" aria-labelledby="catalogue-title">
                {head}
                <p className="mt-3 max-w-prose text-muted">{said}</p>
            </section>
        )
    }
    if (list.isPending) {
        return null
    }
    if (query === undefined && from !== null && artifacts.length === 0 && !undo) {
        return (
            <Notice title={`Nothing from ${from}`}>
                <p>No artifact you can read came from {from}.</p>
                <EveryArtifact />
            </Notice>
        )
    }
    if (nothing && boards.length === 0) {
        return (
            <>
                {empty}
                {undo}
            </>
        )
    }
    return (
        <section className="catalogue" aria-labelledby="catalogue-title">
            {intro === undefined ? null : <div className="mb-6 max-w-prose font-ui text-sm text-muted">{intro}</div>}
            {boards.length > 0 ? (
                <section className="mb-12" aria-labelledby="boards-title">
                    <h2 id="boards-title" className="title">
                        Boards
                    </h2>
                    <ol className="mt-6 border-t border-rule">
                        {boards.map((board) => (
                            <BoardEntry key={board.id} board={board} />
                        ))}
                    </ol>
                </section>
            ) : null}
            {head}
            {whole ? <OriginFilters origins={origins} /> : null}
            {whole ? null : (
                <p className="mt-2 font-ui text-sm text-muted">
                    {filters.join(', ')} &middot; <EveryArtifact />
                </p>
            )}
            {namespace === undefined && signedIn ? (
                <div className="sticky top-0 z-10 mt-3 flex flex-wrap items-center gap-x-5 bg-wall font-ui text-sm">
                    {mine.length > 0 ? (
                        <>
                            <button
                                type="button"
                                ref={selectAll}
                                className="action min-h-11"
                                disabled={archive.isPending}
                                onClick={() => pick(selected.length > 0 ? [] : mine)}
                            >
                                {selected.length > 0 ? 'Clear selection' : 'Select all shown'}
                            </button>
                            <button
                                type="button"
                                className="action action-primary min-h-11"
                                disabled={selected.length === 0 || archive.isPending}
                                onClick={() => archive.mutate(selected, { onSuccess: () => pick([]) })}
                            >
                                {selected.length > 0
                                    ? `Archive ${count(selected.length, 'artifact')}`
                                    : 'Archive selected'}
                            </button>
                        </>
                    ) : null}
                    <Link to="/archived" className="link ml-auto py-3">
                        Archived
                    </Link>
                </div>
            ) : null}
            {archive.error ? <ArchiveError error={archive.error} /> : null}
            {undo}
            {query !== undefined && artifacts.length === 0 ? (
                <p className="mt-6 max-w-prose text-muted">
                    Nothing you can read holds these words in its title, its page, or its comments. A word is found
                    where a word starts: &ldquo;retr&rdquo; finds &ldquo;retry&rdquo;.
                </p>
            ) : (
                <ol className={namespace === undefined ? 'border-t border-rule' : 'mt-6 border-t border-rule'}>
                    {artifacts.map((artifact) => (
                        <li className="entry flex items-center" key={artifact.id}>
                            {artifact.owned && namespace === undefined ? (
                                <label className="-ml-4 flex min-h-11 cursor-pointer items-center self-stretch px-4">
                                    <input
                                        type="checkbox"
                                        className="size-4 cursor-pointer accent-accent"
                                        aria-label={`Select ${artifact.title}`}
                                        checked={picked.includes(artifact.id)}
                                        disabled={archive.isPending}
                                        onChange={(event) =>
                                            pick(
                                                event.target.checked
                                                    ? [...picked, artifact.id]
                                                    : picked.filter((id) => id !== artifact.id),
                                            )
                                        }
                                    />
                                </label>
                            ) : null}
                            <Entry artifact={artifact} news={news.has(artifact.id)} />
                        </li>
                    ))}
                </ol>
            )}
            {list.hasNextPage ? (
                <button
                    type="button"
                    className="action mt-6"
                    onClick={() => void list.fetchNextPage()}
                    disabled={list.isFetchingNextPage}
                >
                    Older
                </button>
            ) : null}
            {after === undefined ? null : <div className="mt-12 max-w-prose font-ui text-sm text-muted">{after}</div>}
        </section>
    )
}

/** What a page says in place of its list when the deployment has no database. */
export function NeedsDatabase() {
    return (
        <Notice title="Louvre needs its database">
            <p>
                This deployment has no Postgres database yet. Set DATABASE_URL (or connect a Postgres store in Vercel,
                which sets POSTGRES_URL), then reload: Louvre makes its tables itself.
            </p>
            <p>docs/DEPLOY.md has every step.</p>
        </Notice>
    )
}

/** The way back from a filtered list to the whole one, on the same page. */
function EveryArtifact() {
    return (
        <Link to="." search={{}} className="link">
            Every artifact
        </Link>
    )
}

function Entry({ artifact, news }: { artifact: Listed; news: boolean }) {
    const from = provenance(artifact.origin)
    const { found } = artifact
    // A search that found words in a comment opens the artifact at its thread, as the inbox opens its news.
    const thread = found?.comments[0]?.thread_id
    return (
        <Link
            to="/a/$artifactId"
            params={{ artifactId: artifact.id }}
            search={thread === undefined ? {} : { t: thread }}
            className="entry-link min-w-0 flex-1"
        >
            <span className="entry-title">{found ? <Marked runs={found.title} /> : artifact.title}</span>
            <span className="entry-meta">
                {news ? <span className="text-accent">New to you</span> : null}
                <span>{artifact.namespace}</span>
                {from ? <span className="text-ink">{from}</span> : null}
                <span>{ago(artifact.updated_at)}</span>
                {artifact.latest_version > 1 ? <span>{count(artifact.latest_version, 'version')}</span> : null}
                {artifact.awaiting > 0 ? (
                    <span className="text-accent">Your answer is wanted</span>
                ) : artifact.open_decisions > 0 ? (
                    <span>{count(artifact.open_decisions, 'open decision')}</span>
                ) : null}
            </span>
            {artifact.open_threads > 0 ? (
                <span className="entry-open">{artifact.open_threads} open</span>
            ) : (
                <span className="entry-open text-muted">&mdash;</span>
            )}
            {found ? <FoundLines found={found} /> : null}
        </Link>
    )
}

function BoardEntry({ board }: { board: ListedBoard }) {
    return (
        <li className="entry">
            <Link to="/b/$boardId" params={{ boardId: board.id }} className="entry-link">
                <span className="entry-title">{board.title}</span>
                <span className="entry-meta">
                    <span>{board.namespace}</span>
                    <span className="text-ink">{count(board.frames, 'frame')}</span>
                </span>
                {board.open_threads > 0 ? (
                    <span className="entry-open">{board.open_threads} open</span>
                ) : (
                    <span className="entry-open text-muted">&mdash;</span>
                )}
            </Link>
        </li>
    )
}

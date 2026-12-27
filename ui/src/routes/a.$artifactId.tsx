import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'

import { MAX_OPS } from '@/bridge/edits'
import { mapPlaceOf } from '@/bridge/protocol'
import type { FromBridge, MapPlace, Mark, Place, Selected } from '@/bridge/protocol'
import type { Anchor } from '@/bridge/text'
import { ArchivedLink } from '@/components/archived'
import { ChangeNote } from '@/components/change-note'
import { ChangesSummary } from '@/components/changes-summary'
import { DecisionCard } from '@/components/decision'
import { EditPanel, HeldLine } from '@/components/editing'
import { Frame, MOST_HEIGHT } from '@/components/frame'
import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { PresenceLine } from '@/components/presence'
import { SinceLine, VersionNotes } from '@/components/since'
import { ThreadNote } from '@/components/thread-note'
import type { Draft } from '@/components/thread-note'
import { SignInLink } from '@/components/sign-in'
import {
    ApiError,
    artifactDecisionsQuery,
    artifactQuery,
    boardQuery,
    compareQuery,
    DEMO_NAMESPACE,
    isRefusal,
    pageErrorsQuery,
    presenceQuery,
    sessionQuery,
    THREADS_POLL,
    threadsQuery,
    useArchive,
    useMarkRead,
    useReportPageError,
    useThreadWrites,
} from '@/lib/api'
import type { Account, Decision, Detail, RecordedError, Thread, ThreadPlace } from '@/lib/api'
import { changeMarks, featureMarks, featureNotes, notesOf, SUMMARY, tally } from '@/lib/changes'
import { answerBody } from '@/lib/answers'
import { passageId, rank } from '@/lib/decisions'
import { heldOf, newKey, useEditing, useStaying, useStranded, useTrays, useUnsent } from '@/lib/editing'
import { follow, REVISING_POLL, revising } from '@/lib/follow'
import { ago, count, provenancePair, roman, whereSaid } from '@/lib/format'
import { clearSelection, showPlace } from '@/lib/frame'
import { GAP, place } from '@/lib/layout'
import { workingOn } from '@/lib/presence'
import { useStandStill } from '@/lib/still'
import { useTheme } from '@/lib/theme'
import { useOutside } from '@/lib/outside'
import { usePageTitle } from '@/lib/title'
import { useWatch } from '@/lib/watch'
import { saw } from '@/lib/seen'

/** At this width and below, the margin is a bottom sheet (ui/DESIGN.md, "Layout"). */
const NARROW = '(max-width: 960px)'
/** A screen read by touch, a phone's or a tablet's, where a reader may comment where they stand. */
const TOUCH = '(pointer: coarse)'
/** How a reading of where the reader stands is asked for: as near as the device can, fresh within half a minute. */
const READING: PositionOptions = { enableHighAccuracy: true, timeout: 20_000, maximumAge: 30_000 }
/** How long Undo stays offered after a thread is resolved, in milliseconds. */
const UNDO_MS = 5000
/** How long a new comment waits for the page to say where its words are, in milliseconds: past the longest a map takes
 *  to pan to a place. */
const UNPLACED_MS = 2000

function isGone(thread: Thread): boolean {
    return thread.anchor_status === 'passage_gone'
}

/**
 * A thread's place on a map, or a decision's option's, as the map kit names it: a feature by its id, a point or a box
 * by its coordinates, and a point read where its reader stood with how sure the reading is.
 */
function mapPlace(kept: ThreadPlace | null): MapPlace | null {
    if (!kept) {
        return null
    }
    // A box is drawn by its sides, its `bbox`; a point by its coordinates.
    const coordinates = kept.kind === 'box' ? kept.geometry?.bbox : kept.geometry?.coordinates
    return mapPlaceOf({ kind: kept.kind, id: kept.id, coordinates, accuracy: kept.accuracy })
}

/** Say why the browser gave no reading of where the reader stands. */
function unread(error: GeolocationPositionError): string {
    return error.code === error.PERMISSION_DENIED
        ? 'Louvre may not read where you are: allow it for this site in your browser’s settings.'
        : 'Your device could not say where you are. Try again in the open.'
}

/** Find a thread's note in the margin. */
function noteOf(rail: HTMLElement | null, id: string): HTMLElement | null {
    return (
        rail?.querySelector<HTMLElement>(
            `:scope > .thread[data-id="${CSS.escape(id)}"], .gone > .thread[data-id="${CSS.escape(id)}"]`,
        ) ?? null
    )
}

/** Where a note of the margin comes to rest, from the window's top: the margin moves its notes there over a moment. */
function restsAt(rail: HTMLElement | null, id: string): number {
    const note = noteOf(rail, id)
    const top = Number.parseFloat(note?.style.top ?? '')
    if (!rail || !note || Number.isNaN(top)) {
        return note?.getBoundingClientRect().top ?? 0
    }
    return rail.getBoundingClientRect().top + top
}

/** Which version the page shows, what it is compared with, and the board frame it was opened from, if any. */
interface Search {
    /** The version, when it is not the latest. */
    v?: number
    /** The earlier version whose changes it shows, when it shows them. */
    changes?: number
    /** The board it was opened from. */
    board?: string
    /** The frame on that board, whose width the page is shown at. */
    frame?: string
    /** A decision to open the page at, shown whole and scrolled to. */
    decision?: string
    /** The thread to open, as the inbox links to it. */
    t?: string
}

/** An artifact's page: a version in its frame, its threads in the margin (ui/DESIGN.md). */
export const Route = createFileRoute('/a/$artifactId')({
    validateSearch: (search: Record<string, unknown>): Search => {
        const v = Number(search['v'])
        const changes = Number(search['changes'])
        const { board, frame, decision, t } = search
        return {
            ...(Number.isInteger(v) && v > 0 ? { v } : {}),
            ...(Number.isInteger(changes) && changes > 0 ? { changes } : {}),
            ...(typeof board === 'string' && typeof frame === 'string' ? { board, frame } : {}),
            ...(typeof decision === 'string' ? { decision } : {}),
            ...(typeof t === 'string' && t ? { t } : {}),
        }
    },
    component: ArtifactPage,
})

function ArtifactPage() {
    const { artifactId } = Route.useParams()
    const session = useQuery(sessionQuery)
    const account = session.data?.account
    return <Reading key={`${artifactId} ${account?.id ?? ''}`} artifactId={artifactId} account={account} />
}

// Keep a reply here while the exhibit gives way to a missing link or an archive notice. Never store it on disk
// or carry it to another account or page.
interface Reply {
    body: string
    key?: string
    pending?: boolean
}

function useReplies() {
    return useState<Readonly<Record<string, Reply | undefined>>>({})
}

function Reading({ artifactId, account }: { artifactId: string; account: Account | null | undefined }) {
    const archive = useArchive()
    const replies = useReplies()
    const drafts = Object.entries(replies[0]).flatMap(([id, reply]) => {
        if (!reply?.body.trim()) {
            return []
        }
        let message = 'Your reply was not sent. You can copy it here.'
        if (reply.pending) {
            message = 'Waiting for confirmation of your reply.'
        } else if (reply.key) {
            message = 'Your reply may have been saved. You can safely retry it after restore.'
        }
        return (
            <label className="grid gap-2 font-ui text-sm text-ink" key={id}>
                {message}
                <textarea
                    aria-label={reply.key ? 'Pending reply' : 'Unsent reply'}
                    readOnly
                    className="w-full border border-rule p-2"
                    value={reply.body}
                />
            </label>
        )
    })
    // Read again while the page is shown, so a version an agent publishes comes to it (ui/DESIGN.md, "Following").
    const detail = useQuery({ ...artifactQuery(artifactId), refetchInterval: THREADS_POLL })
    // Not while it is refused: an artifact restored is watched afresh as it comes back.
    useWatch('artifact', artifactId, detail.error ? null : detail.data?.watch)
    if (detail.error) {
        const missing = detail.error instanceof ApiError && [403, 404].includes(detail.error.status)
        const explanation =
            drafts.length > 0
                ? 'This artifact is archived or unavailable.'
                : 'Check the link or ask the person who sent it.'
        const signIn = detail.error instanceof ApiError && detail.error.status === 401
        return (
            <>
                <Header />
                <Notice title={missing ? 'No such artifact' : signIn ? 'Sign in to read this' : 'It did not load'}>
                    <p>{missing ? explanation : detail.error.message}</p>
                    {drafts}
                    {signIn ? (
                        <SignInLink className="link">Sign in</SignInLink>
                    ) : (
                        <Link to="/" className="link">
                            Every artifact
                        </Link>
                    )}
                </Notice>
            </>
        )
    }
    // Opened afresh, never from what this tab kept of it: what came while its reader was away is offered to them, and
    // what they had read is as the server has it now.
    if (!detail.data || !detail.isFetchedAfterMount || account === undefined) {
        return <Header />
    }
    if ('archived' in detail.data) {
        return (
            <>
                <Header />
                <ArchivedLink artifact={detail.data.archived} receipt={archive.data}>
                    {drafts}
                </ArchivedLink>
            </>
        )
    }
    return <Exhibit archive={archive} repliesState={replies} detail={detail.data} account={account} />
}

function Exhibit({
    detail,
    account,
    archive,
    repliesState,
}: {
    repliesState: ReturnType<typeof useReplies>
    detail: Detail
    account: Account | null
    archive: ReturnType<typeof useArchive>
}) {
    const { artifact, versions } = detail
    const search = Route.useSearch()
    const navigate = useNavigate()
    const demo = useQuery(sessionQuery).data?.demo ?? false
    const trays = useTrays(artifact.id, account?.id ?? '')
    const version = useStaying(trays, artifact.latest_version, search.v)
    const latest = version === artifact.latest_version
    const shown = versions.find((v) => v.n === version)
    // Opened from a board's frame: shown at the frame's width, with the way back to the board.
    const framed =
        search.board !== undefined && search.frame !== undefined ? { board: search.board, frame: search.frame } : {}
    const board = useQuery({ ...boardQuery(search.board ?? ''), enabled: search.board !== undefined })
    const boardFrame = board.data?.frames.find((f) => f.id === search.frame && f.artifact.id === artifact.id)
    // As the page moves to another version, its threads stay up until they are read against that one.
    const threadsResult = useQuery({ ...threadsQuery(artifact.id, version), placeholderData: keepPreviousData })
    // Comparing with an earlier version: its changes are marked and noted in place of the threads.
    const comparing = search.changes !== undefined && search.changes < version ? search.changes : null
    const comparisonResult = useQuery({
        ...compareQuery(artifact.id, comparing ?? 1, version),
        enabled: comparing !== null,
    })
    const comparison = comparing === null ? undefined : comparisonResult.data
    // The changes to its words, then to the features on its map, each noted in the margin level with it.
    const wordChanges = comparison ? notesOf(comparison) : []
    const mapChanges = comparison ? featureNotes(comparison) : []
    const changes = [...wordChanges, ...mapChanges]
    const since = versions.find((v) => v.n === comparing)?.created_at ?? ''
    // The page as it is, without the comparison: where leaving it, or a link to another version's, goes.
    const here = { ...(latest ? {} : { v: version }), ...framed }
    const threads = threadsResult.data?.threads ?? []
    // The agents at work on it now, read again every few seconds while the page is shown.
    const present = useQuery(presenceQuery(artifact.id)).data?.present ?? []
    const writes = useThreadWrites(artifact.id)
    const { artifact: markRead } = useMarkRead()
    // Open decisions first, those awaiting the reader before the rest, each group newest first.
    const decisions = (useQuery(artifactDecisionsQuery(artifact.id)).data?.decisions ?? []).toSorted(
        (a, b) => rank(a) - rank(b),
    )
    const [toggled, setToggled] = useState<Record<string, boolean>>({})
    const shownWhole = (d: Decision) => toggled[d.id] ?? (d.state === 'open' || d.id === search.decision)
    const theme = useTheme()
    const narrow = useMedia(NARROW)
    const touch = useMedia(TOUCH)
    const inFrame = useInFrame()

    const [replies, setReplies] = repliesState
    const [active, setActive] = useState<string | null>(
        search.t ?? Object.keys(replies).find((id) => replies[id]) ?? null,
    )
    const [hover, setHover] = useState<string | null>(null)
    const [showResolved, setShowResolved] = useState(false)
    const [draft, setDraft] = useState<Draft | null>(null)
    const [places, setPlaces] = useState<Record<string, Place>>({})
    // How tall the version last laid out was: its room is kept until another has said how tall it is, so the page
    // never shrinks under the reader and loses where they were.
    const [laid, setLaid] = useState({ version, height: 0 })
    const [selection, setSelection] = useState<{ selected: Selected; top: number; left: number } | null>(null)
    const [toast, setToast] = useState<{ text: string; undo?: () => void; label?: string } | null>(null)
    const [archiving, setArchiving] = useState(false)
    const [locating, setLocating] = useState(false)
    // The thread that was open as a version landed, which stays beside its changes, or was just sent, and where its
    // note stood, from the frame's top: there it stays until its words are placed, or for good when they are not in
    // the version.
    const [beside, setBeside] = useState<{ id: string; top: number } | null>(null)
    // A thread opened from the comparison's summary, to scroll to once the page has placed its passage.
    const pendingScroll = useRef<string | null>(null)
    // Whether edit mode is to be turned on once the comparison is left.
    const pendingEdit = useRef(false)
    // Whether a draft was just started, and is not yet known to be on the screen.
    const arriving = useRef(false)
    // The latest version whose changes the reader has seen or been told of, and the latest they were told of while
    // writing, its changes to be marked after.
    const followed = useRef(artifact.latest_version)
    const told = useRef(artifact.latest_version)
    // The version that landed as the page was open, and the one its changes were marked since.
    const [landed, setLanded] = useState<{ version: number; base: number } | null>(null)
    // The version what lands is compared with, however many come before the reader acts again: the one they last
    // commented on, replied to, or closed the changes at, else the one they opened, or chose to compare with.
    const actedAt = useRef(comparing ?? version)
    const turned = useRef({ chosen: search.v, comparing })
    const noteTurn = useEffectEvent(() => {
        const was = turned.current
        turned.current = { chosen: search.v, comparing }
        // Not as a version lands under them: only what they close, choose, or are shown.
        if (was.comparing !== comparing || was.chosen !== search.v) {
            actedAt.current = comparing ?? version
        }
        if (was.comparing !== null && comparing === null) {
            // Closed, a landing is over: the same changes opened again are not news.
            setLanded(null)
        }
    })
    useEffect(() => noteTurn())
    const acted = () => {
        // One that came as they wrote is not marked yet: it is, with the rest, once this is sent.
        actedAt.current = followed.current
    }
    // What came between the newest version the reader had read and the one they opened, until they are shown it: what
    // lands while they are here is no part of it.
    const [offer, setOffer] = useState(
        detail.read_version !== null && detail.read_version < artifact.latest_version
            ? { read: detail.read_version, through: artifact.latest_version }
            : null,
    )
    if (offer && comparing !== null && comparing <= offer.read && version >= offer.through) {
        setOffer(null)
    }
    // The comparison whose first change the page is to go to, once it is placed, and whether the page is at it yet:
    // left, it is asked for no more.
    const pendingFirst = useRef<{ base: number; head: number; begun: boolean } | null>(null)
    // The change it went to, whose note is to have the focus once it is open: in the sheet, none can before.
    const pendingFocus = useRef<string | null>(null)
    // The change whose note is open, by its words, and those of the one that was as another version landed.
    const opened = useRef<{ id: string; exact: string } | null>(null)
    const reopening = useRef<string | null>(null)
    // How many drafts were started on this visit.
    const drafts = useRef(0)
    // A place the map is to pan and zoom to, once the frame has been told of its mark.
    const pendingShow = useRef<string | null>(null)
    // The threads with news for the reader on this visit: kept once the page has marked them read, so they still say
    // so, and grown as news comes while the page is open.
    const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set())

    const frameRef = useRef<HTMLIFrameElement>(null)
    const askedRef = useRef<HTMLElement>(null)
    const still = useStandStill(artifact.latest_version, frameRef, askedRef)
    const railRef = useRef<HTMLElement>(null)
    const versionsRef = useRef<HTMLDivElement>(null)
    const toggleRef = useRef<HTMLButtonElement>(null)
    const goneRef = useRef<HTMLDivElement>(null)

    const signedIn = account !== null
    const writable = signedIn && latest
    const isMap = shown?.content_type === 'application/geo+json'
    // The reader edits the latest version, or one they have changes on, not yet sent (ui/DESIGN.md, "Editing").
    // The version, before the latest, that the reader left changes on: the one shown, else the newest such.
    const stranded = useStranded(trays, version, artifact.latest_version)
    const left = useUnsent(trays, stranded ?? version).tray.changes.length
    // The version whose page the map kit draws, as its bridge says: a map on an HTML page takes no edits either.
    const [mapped, setMapped] = useState<number | null>(null)
    const { tray: kept } = useUnsent(trays, version)
    const takesEdits =
        signedIn && !isMap && mapped !== version && (latest || kept.changes.length + kept.past.length > 0)
    const editing = useEditing({
        artifactId: artifact.id,
        trays,
        version,
        // A comparison shows the version as published: it makes way for edit mode.
        editable: takesEdits && comparing === null,
        drawn: comparing === null,
        frameRef,
        railRef,
        toggleRef,
        narrow,
        theme,
    })
    const held = heldOf(editing.sent, threads, present)
    // While an agent says it is revising, or one is here that has not done what the reader sent it, what it does is
    // read again sooner, so it comes as it lands.
    const soon = revising(present) || (held !== null && !held.done && present.length > 0) ? REVISING_POLL : false
    useQuery({ ...artifactQuery(artifact.id), refetchInterval: soon, refetchIntervalInBackground: false })
    useQuery({
        ...threadsQuery(artifact.id, version),
        refetchInterval: held === null ? false : soon,
        refetchIntervalInBackground: false,
    })
    // What the page threw, or was refused, as it ran here, recorded once each for its agent (ui/DESIGN.md, "Page
    // errors"): by a signed-in reader, whose report Louvre takes for the page's word about itself.
    const pageErrors = useQuery({ ...pageErrorsQuery(artifact.id, version), enabled: signedIn }).data?.errors ?? []
    const reportError = useReportPageError(artifact.id, version)
    const reported = useRef(new Set<string>())

    // Which threads go where: on a passage in this version, on the whole page, or on a passage gone from it.
    const visible = (t: Thread) => t.state === 'open' || showResolved || t.id === active
    const anchored = threads.filter((t) => t.anchor && !isGone(t) && places[t.id] && visible(t))
    anchored.sort((a, b) => (places[a.id]?.top ?? 0) - (places[b.id]?.top ?? 0))
    const unplaced = threads.filter((t) => (!t.anchor || (!isGone(t) && !places[t.id])) && visible(t))
    const besideThread =
        comparing === null && beside?.id !== active ? undefined : threads.find((t) => t.id === beside?.id)
    // On the page as it is, that thread is among the others, but for one whose words have gone, which stands with them.
    const stood = besideThread && isGone(besideThread) ? [besideThread] : []
    const gone = threads.filter((t) => isGone(t) && visible(t) && !stood.includes(t))
    const numbers = new Map(anchored.map((t, i) => [t.id, i + 1]))
    const placedChanges = changes.filter((c) => c.anchor && places[c.id])
    placedChanges.sort((a, b) => (places[a.id]?.top ?? 0) - (places[b.id]?.top ?? 0))
    const unplacedChanges = changes.filter((c) => !c.anchor || !places[c.id])
    // Whether the version's page is laid out: until then, the places are the one before's.
    const drawn = laid.version === version
    const placedAll = comparison !== undefined && drawn
    const outside = useOutside({
        key: placedAll && landed?.version === version && landed.base === comparing ? `${comparing} ${version}` : null,
        coming: landed !== null && comparing !== null && !placedAll,
        ids: placedChanges.map((c) => c.id),
        places,
        frameRef,
        coverRef: railRef,
        covered: narrow && active !== null,
    })
    const topOf = (id: string) => places[id]?.top ?? (id === beside?.id ? beside.top : 0)
    const noted = [...unplacedChanges, ...placedChanges, ...(besideThread ? [besideThread] : [])]
    const compared = [{ id: SUMMARY, anchor: null }, ...noted.toSorted((a, b) => topOf(a.id) - topOf(b.id))]
    // What the margin holds, in its order: the comparison's summary and changes, or the threads and a draft.
    const railed: { id: string; anchor: Anchor | null }[] =
        comparing === null
            ? editing.on
                ? []
                : [...unplaced, ...anchored, ...stood, ...(draft ? [draft] : [])]
            : compared
    const order =
        comparing === null
            ? [...unplaced, ...anchored, ...stood, ...gone].map((t) => t.id)
            : railed.map((item) => item.id)
    const open = threads.filter((t) => t.state === 'open').length
    const goneOpen = threads.filter((t) => isGone(t) && t.state === 'open')
    const arrived = threads.filter((t) => t.unread && !fresh.has(t.id))
    if (arrived.length > 0) {
        setFresh(new Set([...fresh, ...arrived.map((t) => t.id)]))
    }
    const freshIds = threads.filter((t) => fresh.has(t.id)).map((t) => t.id)

    const threadMarks: Mark[] = []
    for (const t of threads) {
        if (t.anchor && !isGone(t)) {
            const { id, anchor, state } = t
            // The page marks where an agent is at work only while it has word of it, not once it is quiet, and only
            // where a note says so.
            const working = visible(t) && workingOn(present, id).some((p) => !p.quiet)
            threadMarks.push({ id, anchor, place: mapPlace(t.place), state, n: numbers.get(id) ?? null, working })
        }
    }
    // Beside a comparison, a thread's passage is lit only while its note is hovered, so the changes to its words show.
    const besideMarks = threadMarks
        .filter((m) => m.id === beside?.id)
        .map((m): Mark => ({
            id: m.id,
            anchor: m.anchor,
            place: m.place,
            state: 'passage',
            n: null,
            working: m.working,
        }))
    const marks: Mark[] =
        comparing === null
            ? editing.on
                ? []
                : threadMarks
            : [...besideMarks, ...changeMarks(wordChanges), ...featureMarks(mapChanges)]
    if (draft?.anchor) {
        marks.push({ id: draft.mark, anchor: draft.anchor, place: draft.place, state: 'draft', n: null })
    }
    // What the frame knows a thread or a draft by.
    const markOf = (id: string | null) => (id === 'draft' ? (draft?.mark ?? null) : id)
    // Each option's passage, lit only while its option is hovered or shown.
    for (const d of decisions) {
        for (const o of d.options) {
            if (o.anchor) {
                const onMap = mapPlace(o.place)
                marks.push({ id: passageId(d, o), anchor: o.anchor, place: onMap, state: 'passage', n: null })
            }
        }
    }

    // To another version of the page, or into or out of its changes. It is the page they are reading, so they stay
    // where they were in it; the router would take them to its top.
    const turnTo = (to: Search, replace = false) => {
        setBeside(null)
        void navigate({
            to: '/a/$artifactId',
            params: { artifactId: artifact.id },
            search: to,
            replace,
            resetScroll: false,
        })
    }

    const activate = (id: string | null) => {
        setActive(id)
        if (id !== 'draft') {
            setDraft(null)
        }
        const thread = threads.find((t) => t.id === id)
        if (thread?.state === 'resolved') {
            setShowResolved(true)
        }
    }

    const scrollToPassage = (id: string) => {
        const frame = frameRef.current
        const at = places[id]
        still.going()
        if (frame && at) {
            const top = frame.getBoundingClientRect().top + scrollY + at.top
            scrollTo({ top: Math.max(0, top - innerHeight / 3), behavior: glide() })
        } else {
            noteOf(railRef.current, id)?.scrollIntoView({ block: 'center', behavior: glide() })
        }
    }

    // Pan and zoom the map to a place, or a feature changed, once the frame has its mark: the page renders first.
    const show = (id: string) => {
        pendingShow.current = id
    }
    const showPending = useEffectEvent(() => {
        const id = markOf(pendingShow.current)
        if (id && marks.some((m) => m.id === id)) {
            pendingShow.current = null
            showPlace(frameRef.current, id)
        }
    })
    useEffect(() => showPending())

    // A change to a feature on the map is shown there as its note opens, wherever the map was.
    const openChange = (id: string) => {
        activate(id)
        if (mapChanges.some((c) => c.id === id)) {
            show(id)
        }
    }

    const step = (delta: number) => {
        if (order.length === 0) {
            return
        }
        const at = active ? order.indexOf(active) : -1
        const next = at < 0 ? (delta > 0 ? 0 : order.length - 1) : (at + delta + order.length) % order.length
        const id = order[next]
        if (id) {
            openChange(id)
            scrollToPassage(id)
        }
    }

    // What changed since the reader last read it, marked, and the page taken to the first of it.
    const showSince = (read: number) => {
        if (writing('see what changed')) {
            return
        }
        setHover(null)
        setActive(null)
        followed.current = artifact.latest_version
        pendingFirst.current = { base: read, head: version, begun: false }
        turnTo({ ...here, changes: read })
    }
    const focusPending = useEffectEvent(() => {
        const id = pendingFocus.current
        pendingFocus.current = null
        if (id !== null && active === id) {
            const note = noteOf(railRef.current, id)
            ;(note?.querySelector<HTMLElement>('.thread-open') ?? note)?.focus({ preventScroll: true })
        }
    })
    // Before the page goes to a change, whose note is open by the render after.
    useEffect(() => focusPending())
    // To a change, or the summary: its note open, with the focus, as what led there goes from the page.
    const goToChange = (id: string) => {
        // One open already is not opened again, and there is no render to wait for.
        pendingFocus.current = active === id ? null : id
        openChange(id)
        scrollToPassage(id)
    }
    // The change that was open, among those of the version that landed since, if it is still one of them.
    const reopen = useEffectEvent(() => {
        const exact = changes.find((c) => c.id === active)?.anchor?.exact
        if (active !== null && exact !== undefined) {
            opened.current = { id: active, exact }
        }
        if (reopening.current === null || !placedAll || landed?.version !== version) {
            return
        }
        const again = changes.find((c) => c.anchor?.exact === reopening.current)
        if (again && !places[again.id]) {
            // Its place comes a moment after the page's.
            return
        }
        reopening.current = null
        if (again && active === null) {
            // The focus went with its note, if it was there.
            pendingFocus.current = document.activeElement === document.body ? again.id : null
            setActive(again.id)
        }
    })
    useEffect(() => reopen())
    const goToFirst = useEffectEvent((late = false) => {
        const asked = pendingFirst.current
        if (!asked) {
            return
        }
        const there = comparing === asked.base && version === asked.head
        if ((!there && asked.begun) || comparisonResult.isError) {
            pendingFirst.current = null
            return
        }
        asked.begun = there
        // One with no words to find has no place in the page, and its note is at the top of the margin.
        const first = placedChanges[0] ?? (late ? unplacedChanges[0] : undefined)
        if (!there || !comparison || (!first && changes.length > 0)) {
            return
        }
        pendingFirst.current = null
        goToChange(first?.id ?? SUMMARY)
    })
    useEffect(() => goToFirst())
    useEffect(() => {
        if (!comparison) {
            return
        }
        const timer = setTimeout(() => goToFirst(true), UNPLACED_MS)
        return () => clearTimeout(timer)
    }, [comparison])

    // To the next thread with news after the active one, open or resolved, in the order they were started.
    const nextFresh = () => {
        const id = freshIds[(freshIds.indexOf(active ?? '') + 1) % freshIds.length]
        if (id) {
            activate(id)
            scrollToPassage(id)
        }
    }

    const startDraft = (
        anchor: Anchor | null,
        onMap: MapPlace | null = null,
        start?: Pick<Draft, 'body' | 'answer' | 'top'>,
    ) => {
        if (!writable) {
            return
        }
        if (comparing !== null) {
            // A comment goes on the page as it is: the comparison makes way for the threads.
            turnTo(here)
        }
        arriving.current = !narrow
        drafts.current += 1
        setDraft({
            id: 'draft',
            mark: `draft-${String(drafts.current)}`,
            anchor,
            place: onMap,
            state: 'draft',
            ...start,
        })
        setActive('draft')
        setSelection(null)
    }

    // Comment on what the reader selected: its words, or an element with none on the page, named on the whole page.
    const commentOn = (selected: Selected) => {
        if (selected.anchor) {
            startDraft(selected.anchor, selected.place, { top: selected.top })
        } else if (selected.label) {
            startDraft(null, null, { body: `On “${selected.label}”: `, top: selected.top })
        } else {
            setToast({ text: 'That passage is too long to comment on; select less.' })
        }
    }

    const close = () => {
        setDraft(null)
        setActive(null)
        if (active && !replies[active]?.pending) {
            setReplies((all) => ({ ...all, [active]: undefined }))
        }
        if (active === null || active === beside?.id) {
            setBeside(null)
        }
    }

    // A comment where the reader stands: Louvre's page reads where they are, never the artifact's frame, and opens a
    // point's thread there, with how sure the reading is, the map shown at it.
    const commentHere = () => {
        setLocating(true)
        navigator.geolocation.getCurrentPosition(
            ({ coords }) => {
                setLocating(false)
                const [lon, lat] = [coords.longitude, coords.latitude].map((v) => Math.round(v * 1e6) / 1e6)
                const standing = mapPlaceOf({ kind: 'point', coordinates: [lon, lat], accuracy: coords.accuracy })
                if (standing?.kind !== 'point') {
                    setToast({ text: 'Your device said where you are in a way Louvre cannot read.' })
                    return
                }
                const words = whereSaid(standing.coordinates, standing.accuracy)
                startDraft({ exact: words, prefix: '', suffix: '' }, standing)
                show('draft')
            },
            (error) => {
                setLocating(false)
                setToast({ text: unread(error) })
            },
            READING,
        )
    }

    // Leave the comparison for one of the threads its summary lists, open on the page.
    const openThread = (id: string) => {
        setHover(null)
        activate(id)
        // They chose where to go: a version that waited for them to finish writing waits no more.
        followed.current = artifact.latest_version
        pendingScroll.current = id
        turnTo(here)
    }
    // The thread that carries the changes last sent, out of edit mode, which has the margin.
    const openSent = () => {
        if (editing.sent) {
            if (editing.on) {
                editing.leave()
            }
            openThread(editing.sent.threadId)
        }
    }
    const scrollPending = useEffectEvent(() => {
        const id = pendingScroll.current
        const thread = threads.find((t) => t.id === id)
        if (comparing !== null || !id || !thread) {
            return
        }
        // A thread on a passage waits for the bridge to place it; one on the page, or on words gone, is in the margin.
        if (places[id] || !thread.anchor || isGone(thread)) {
            pendingScroll.current = null
            // What led here is gone from the page, and the focus with it.
            noteOf(railRef.current, id)?.focus({ preventScroll: true })
            scrollToPassage(id)
        }
    })
    useEffect(() => scrollPending())

    // A draft's note is by its words once the margin has placed it. What of it is off the screen then, as when it was
    // started from the toolbar or by the page's own controls, is scrolled to, and no further.
    const arrive = useEffectEvent((late = false) => {
        const rail = railRef.current
        const note = noteOf(rail, 'draft')
        const known = !draft?.anchor || draft.top !== undefined || places[draft.mark] !== undefined
        if (!arriving.current || !rail || !note || comparing !== null || !(known || late)) {
            return
        }
        arriving.current = false
        const top = restsAt(rail, 'draft')
        const below = top + note.offsetHeight + GAP - innerHeight
        if (top < GAP || below > 0) {
            scrollBy({ top: top < GAP ? top - GAP : below, behavior: 'smooth' })
        }
    })
    useEffect(() => arrive())
    // Its words may be gone from the page by the time they are looked for, as when answering moves the page on: then
    // its note stays at the top of the margin.
    useEffect(() => {
        if (!draft) {
            return
        }
        const timer = setTimeout(() => arrive(true), UNPLACED_MS)
        return () => clearTimeout(timer)
    }, [draft])

    // Edit mode takes the margin from the threads; what the reader is writing there is theirs to send or drop first.
    const unsent = () => {
        const editingOne = railRef.current?.querySelector('.comments textarea') ?? null
        return draft !== null || editingOne !== null || (active !== null && Boolean(replies[active]?.body.trim()))
    }
    const writing = (then: string) => {
        const found = unsent()
        if (found) {
            setToast({ text: `Send or cancel your comment, then ${then}.` })
        }
        return found
    }
    const toggleEditing = () => {
        if (!editing.on && writing('edit the page')) {
            return
        }
        setActive(null)
        setHover(null)
        setSelection(null)
        if (comparing === null) {
            editing.toggle()
        } else {
            pendingEdit.current = true
            turnTo(here)
        }
    }
    const editPending = useEffectEvent(() => {
        if (pendingEdit.current && comparing === null) {
            pendingEdit.current = false
            editing.toggle()
        }
    })
    useEffect(() => editPending())

    // The reader's unsent changes, taken to the version that came while they made them.
    const takeEdits = (from: number) => {
        if (!editing.on && writing('edit the page')) {
            return
        }
        const { taken, clashed, from: old } = editing.take(from, artifact.latest_version)
        const stayed = old.changes.length
        if (stayed > 0) {
            const why = [
                clashed > 0 ? `${clashed} made again on version ${roman(artifact.latest_version)}` : '',
                stayed > clashed ? `${stayed - clashed} past the ${MAX_OPS} one patch holds` : '',
            ]
            const rest = `${stayed} left on version ${roman(from)}: ${why.filter(Boolean).join(', ')}.`
            setToast({ text: `${count(taken, 'change')} taken. ${rest}` })
        }
        turnTo(framed)
    }

    const onKey = (key: string) => {
        if (key === 'Escape') {
            close()
        } else if (key === 'e') {
            if (takesEdits) {
                toggleEditing()
            }
        } else if (key === 'c' && selection && (selection.selected.anchor || selection.selected.label)) {
            commentOn(selection.selected)
        } else if (key === 'j') {
            step(1)
        } else if (key === 'k') {
            step(-1)
        }
    }

    const onBridge = (message: FromBridge) => {
        switch (message.type) {
            case 'layout': {
                if (message.map === true && mapped !== version) {
                    setMapped(version)
                }
                if (JSON.stringify(message.places) !== JSON.stringify(places)) {
                    setPlaces(message.places)
                }
                const height = Math.min(message.height, MOST_HEIGHT)
                if (laid.version !== version || laid.height !== height) {
                    setLaid({ version, height })
                }
                break
            }
            case 'selection': {
                // A control pressed while a comment is being written would be offered once it is sent, long after.
                const pressed = message.selected?.label ?? null
                const selected = draft && pressed !== null ? null : message.selected
                setSelection(selected && { selected, ...addAt(selected) })
                break
            }
            case 'click': {
                if (message.id) {
                    openChange(message.id === draft?.mark ? 'draft' : message.id)
                } else if (active !== 'draft') {
                    setActive(null)
                }
                break
            }
            case 'hover': {
                setHover(message.id === draft?.mark ? 'draft' : message.id)
                break
            }
            case 'key': {
                // The page's own scripts can say any key was pressed, and edit mode is the reader's alone to turn on.
                if (message.key === 'e') {
                    if (takesEdits && !editing.on) {
                        setToast({ text: 'To change this page, press Edit in the toolbar.' })
                    }
                } else {
                    onKey(message.key)
                }
                break
            }
            case 'answer': {
                // An answer from the page's own controls is a draft the reader sends or discards, never a comment by
                // itself; it waits for a comment the reader is writing, and replaces an answer not yet sent.
                if (editing.on) {
                    break
                } else if (!writable) {
                    setToast({ text: signedIn ? 'Answers go on the latest version.' : 'Sign in to send your answer.' })
                } else if (draft && !draft.answer) {
                    setToast({ text: 'Send or cancel your comment, then answer again.' })
                } else {
                    startDraft(message.answer.anchor, null, { body: answerBody(message.answer), answer: true })
                }
                break
            }
            case 'error': {
                const { kind, message: said, where } = message.error
                const key = `${String(version)}\u0000${kind}\u0000${said}\u0000${where}`
                if (signedIn && !reported.current.has(key)) {
                    reported.current.add(key)
                    reportError.mutate(message.error)
                }
                break
            }
            case 'ready':
            case 'edit-selected':
            case 'edit-op':
            case 'edit-missed':
            case 'edit-found':
            case 'edit-key': {
                editing.hear(message)
                break
            }
            default: {
                message satisfies never
            }
        }
    }

    // Where "comment" sits for a selection: in the margin level with it, or above it on a narrow screen.
    const addAt = (selected: Selected) => {
        const frame = frameRef.current?.getBoundingClientRect()
        const rail = railRef.current?.getBoundingClientRect()
        const top = (frame?.top ?? 0) + scrollY + selected.top
        if (narrow || !rail) {
            const middle = (frame?.left ?? 0) + (selected.left + selected.right) / 2
            return { top: top - 36, left: Math.max(16, Math.min(middle - 40, innerWidth - 120)) }
        }
        return { top, left: rail.left + scrollX }
    }

    const onWindowKey = useEffectEvent((event: KeyboardEvent) => {
        if (editing.key(event)) {
            return
        }
        const target = event.target instanceof Element ? event.target : null
        const typing = target?.closest('input, textarea, select') !== null && target !== null
        const chord = event.metaKey || event.ctrlKey || event.altKey
        // Escape closes a thread from anywhere but a field, which handles its own; the letters only off a control.
        const control = target?.closest('button, a') !== null && target !== null
        if (typing || chord || (control && event.key !== 'Escape')) {
            return
        }
        if (['j', 'k', 'c', 'e', 'Escape'].includes(event.key)) {
            onKey(event.key)
        }
    })
    useEffect(() => {
        const listener = (event: KeyboardEvent) => onWindowKey(event)
        globalThis.addEventListener('keydown', listener)
        return () => globalThis.removeEventListener('keydown', listener)
    }, [])

    useEffect(() => {
        if (!toast) {
            return
        }
        const timer = setTimeout(() => setToast(null), UNDO_MS)
        return () => clearTimeout(timer)
    }, [toast])

    usePageTitle(artifact.title)

    // A new version, published while the page is open: a reader of the latest moves to it, its changes since the
    // version they read marked, once they are not writing; one who chose a version is told, and stays.
    const onVersion = useEffectEvent(() => {
        if (editing.sending) {
            // Whether the reader's changes are sent decides where they go: it is asked again once they have, or not.
            return
        }
        const was = followed.current
        const now = artifact.latest_version
        // One who sent changes from the version they are on waits for the agent's, whichever they had chosen.
        const sentHere = editing.sent?.version === version
        const pinned = search.v !== undefined && !sentHere
        const base = sentHere ? version : actedAt.current
        const waiting = trays.get(was).tray.changes.length
        if (now > was && waiting > 0 && !pinned) {
            // Changes not sent are on the version they were made on, which the page stays at until they are taken on.
            followed.current = now
            turnTo({ ...framed, v: was }, true)
            setToast({
                text: `Version ${roman(now)} is here. ${count(waiting, 'change')} of yours not sent.`,
                undo: () => takeEdits(was),
                label: `Take to version ${roman(now)}`,
            })
            return
        }
        if (now <= was) {
            return
        }
        const next = follow({ was, now, pinned, writing: unsent() })
        // The thread the reader has open stays open, and where it stands: the agent's answer is there too.
        const id = comparing === null ? active : (beside?.id ?? null)
        const top = restsAt(railRef.current, id ?? '') - (frameRef.current?.getBoundingClientRect().top ?? 0)
        const stays = id === null ? null : { id, top }
        const news = told.current < now
        told.current = Math.max(told.current, now)
        if (next === 'wait' && comparing === null) {
            if (news) {
                setBeside(stays)
                setToast({ text: `Version ${roman(now)} is here. Its changes are marked once you have sent this.` })
            }
            return
        }
        still.stand()
        followed.current = Math.max(was, now)
        const marked = (from: number) =>
            from === now - 1 ? 'its changes marked' : `the changes since version ${roman(from)} marked`
        if (next === 'compare') {
            setLanded({ version: now, base })
            turnTo({ ...framed, changes: base })
            setBeside(stays)
            if (comparing !== null && active !== SUMMARY && active !== id) {
                // A change of the comparison before, which this one may not have, or not under that id.
                reopening.current = opened.current?.id === active ? opened.current.exact : null
                setActive(null)
            }
            setToast({ text: `Version ${roman(now)} is here, ${marked(base)}.` })
        } else if (next === 'wait') {
            // Its changes are marked with those they are writing beside.
            setLanded(comparing === null ? null : { version: now, base: comparing })
            setToast({ text: `Version ${roman(now)} is here, ${marked(comparing ?? base)}.` })
        } else if (next === 'say' && news) {
            setToast({ text: `Version ${roman(now)} is out.` })
        }
    })
    useEffect(() => onVersion())
    // For a board it is on, which says what is new to them (ui/DESIGN.md, "Boards").
    useEffect(() => {
        if (latest) {
            saw(artifact.id, version)
        }
    }, [artifact.id, latest, version])

    // Edit mode ends as its version gives way to a new one, and what had the focus, the old frame or the margin's
    // controls, goes with it: the reader goes on in the new one.
    const edited = useRef(false)
    const keepFocus = useEffectEvent((on: boolean) => {
        if (edited.current && !on && document.activeElement === document.body) {
            frameRef.current?.focus({ preventScroll: true })
        }
        edited.current = on
    })
    useEffect(() => keepFocus(editing.on), [editing.on])

    // Opened at a decision, from the list of decisions or an agent's link: scroll to it once it has loaded.
    const scrolledTo = useRef<string | null>(null)
    const wanted = decisions.some((d) => d.id === search.decision) ? search.decision : undefined
    useEffect(() => {
        if (wanted && scrolledTo.current !== wanted) {
            scrolledTo.current = wanted
            document.querySelector(`#decision-${CSS.escape(wanted)}`)?.scrollIntoView({ block: 'start' })
        }
    }, [wanted])

    // Opened at a thread, as the inbox links to one: once its passage is placed, it is scrolled to.
    const jumped = useRef(false)
    const jump = useEffectEvent(() => {
        const id = search.t
        const thread = threads.find((t) => t.id === id)
        if (jumped.current || !id || !thread || (thread.anchor && !isGone(thread) && !places[id])) {
            return
        }
        jumped.current = true
        activate(id)
        scrollToPassage(id)
    })
    useEffect(() => jump())

    // The reader has seen the threads as they were read: the page marks the artifact read through them.
    const through = threadsResult.isPlaceholderData ? null : (threadsResult.data?.through ?? null)
    const marked = useRef('')
    const mark = useEffectEvent(() => {
        const key = `${String(version)}:${String(through)}`
        if (!signedIn || through === null || marked.current === key) {
            return
        }
        marked.current = key
        markRead.mutate({ artifactId: artifact.id, version, through })
    })
    useEffect(() => mark())

    useEffect(() => {
        document.body.classList.toggle('sheet-open', narrow && (active !== null || editing.on))
        document.body.classList.toggle('editing', editing.on)
        document.body.classList.toggle('editing-bare', editing.bare && inFrame)
        return () => document.body.classList.remove('sheet-open', 'editing', 'editing-bare')
    }, [narrow, active, editing.on, editing.bare, inFrame])

    // The margin, placed by hand after every render: each thread level with its passage, moved aside to fit.
    const draftTop = (offset: number) => {
        // Where the frame says its words are, or, before it has, where they were selected.
        const top = (draft?.anchor ? places[draft.mark]?.top : undefined) ?? draft?.top
        return top === undefined ? 0 : offset + top
    }
    const layout = useEffectEvent(() => {
        const rail = railRef.current
        const frame = frameRef.current
        if (!rail || !frame) {
            return
        }
        const all = [...rail.querySelectorAll<HTMLElement>(':scope > .thread')]
        if (narrow) {
            for (const node of all) {
                node.style.top = ''
            }
            rail.style.minHeight = ''
            if (goneRef.current) {
                goneRef.current.style.top = ''
            }
            return
        }
        const offset = frame.getBoundingClientRect().top - rail.getBoundingClientRect().top
        const items = railed.flatMap((t) => {
            const node = noteOf(rail, t.id)
            const want = t.id === 'draft' ? draftTop(offset) : t.anchor ? offset + topOf(t.id) : 0
            return node ? [{ id: t.id, node, want, height: node.offsetHeight }] : []
        })
        items.sort((a, b) => a.want - b.want)
        const tops = place(items, active)
        items.forEach((item, i) => {
            item.node.style.top = `${tops[i] ?? 0}px`
        })
        const last = items.at(-1)
        const end = last ? (tops.at(-1) ?? 0) + last.height + 4 * GAP : 0
        const goneHeight = goneRef.current?.offsetHeight ?? 0
        if (goneRef.current) {
            goneRef.current.style.top = `${end}px`
        }
        rail.style.minHeight = `${end + goneHeight + GAP}px`
    })
    useLayoutEffect(() => layout())
    useLayoutEffect(() => {
        // More versions than fit scroll in their row, and the one shown is brought to its middle, again when the row
        // gets another width, unless the reader has scrolled it since. Only the row moves: scrollIntoView would move
        // the page too, under its reader.
        const row = versionsRef.current
        const current = row?.querySelector<HTMLElement>(`[aria-label="Version ${version}"]`)
        if (!row || !current) {
            return
        }
        let placed: number | null = null
        const observer = new ResizeObserver(() => {
            // A row that gets wider may hold less to scroll, and is moved for it by the browser.
            const untouched = placed === null ? row.scrollLeft : Math.min(placed, row.scrollWidth - row.clientWidth)
            if (Math.abs(row.scrollLeft - untouched) > 1) {
                return
            }
            row.scrollLeft = current.offsetLeft - (row.clientWidth - current.offsetWidth) / 2
            placed = row.scrollLeft
        })
        observer.observe(row)
        return () => observer.disconnect()
    }, [version])
    useEffect(() => {
        const observer = new ResizeObserver(() => layout())
        for (const node of railRef.current?.querySelectorAll('.thread') ?? []) {
            observer.observe(node)
        }
        const listener = () => {
            setSelection(null)
            layout()
        }
        globalThis.addEventListener('resize', listener)
        return () => {
            observer.disconnect()
            globalThis.removeEventListener('resize', listener)
        }
    })

    const resolve = (thread: Thread, resolved: boolean) => {
        writes.resolve.mutate({ threadId: thread.id, resolved })
        if (resolved) {
            if (active === thread.id) {
                setActive(null)
            }
            if (beside?.id === thread.id) {
                setBeside(null)
            }
            setToast({
                text: 'Thread resolved',
                undo: () => writes.resolve.mutate({ threadId: thread.id, resolved: false }),
            })
        }
    }

    // Words the reader has changed on the page are in no version yet, so no comment can be on them.
    const onEdited = (error: unknown): never => {
        if (editing.changed && error instanceof ApiError && error.code === 'anchor_not_found') {
            throw new Error('Those words are your own change, in no version yet. Comment on the page, or put it back.')
        }
        throw error
    }

    const note = (thread: Thread | Draft) => {
        const id = thread.id
        return (
            <ThreadNote
                key={id}
                thread={thread}
                n={commenting ? (numbers.get(id) ?? null) : null}
                active={active === id}
                hovered={hover === id}
                fresh={fresh.has(id)}
                sheet={narrow}
                working={thread.state === 'draft' ? [] : workingOn(present, id)}
                gone={thread.state !== 'draft' && isGone(thread)}
                version={version}
                account={account}
                writable={writable}
                onActivate={() => activate(id)}
                onHover={(on) => setHover(on ? id : null)}
                reply={replies[id]?.body}
                sending={Boolean(replies[id]?.pending)}
                onType={(body) => setReplies((all) => ({ ...all, [id]: body ? { body } : undefined }))}
                onClose={close}
                onReply={async (body) => {
                    if (thread.state === 'draft') {
                        // A place's words are the server's to say, from the version: the page sends the place alone.
                        const onMap = thread.place
                        const anchor = onMap ? null : thread.anchor
                        const made = await writes.start.mutateAsync({ anchor, place: onMap, body }).catch(onEdited)
                        acted()
                        clearSelection(frameRef.current)
                        setDraft(null)
                        setActive(made.thread_id)
                        setBeside({ id: made.thread_id, top: places[thread.mark]?.top ?? thread.top ?? 0 })
                        return
                    }
                    // A late answer can outlive this exhibit. Keep its key and text in Reading until we know.
                    const written = replies[id]?.body ?? body
                    const key = replies[id]?.key ?? newKey()
                    const finish = (remaining?: Reply) =>
                        setReplies((all) => (all[id]?.key === key ? { ...all, [id]: remaining } : all))
                    setReplies((all) => ({ ...all, [id]: { body: written, key, pending: true } }))
                    try {
                        await writes.reply.mutateAsync({ threadId: id, body, key })
                    } catch (error) {
                        finish(isRefusal(error) && !replies[id]?.key ? { body: written } : { body: written, key })
                        throw error
                    }
                    finish()
                    acted()
                }}
                onResolve={(resolved) => {
                    if (thread.state !== 'draft') {
                        resolve(thread, resolved)
                    }
                }}
                onEdit={(commentId, body) => writes.edit.mutateAsync({ commentId, body })}
                onDelete={(commentId) => writes.remove.mutate(commentId)}
            />
        )
    }

    // The versions a comparison is over.
    const between = versions.filter((v) => comparing !== null && v.n > comparing && v.n <= version)
    // The steps to what a version that landed changed out of view, while any of it has not been in view.
    const steps = [
        { way: 'above', arrow: '↑', ids: outside?.above ?? [] },
        { way: 'below', arrow: '↓', ids: outside?.below ?? [] },
    ].filter(({ ids }) => ids.length > 0)

    const from = provenancePair(artifact.origin)
    // The demo's own list holds the demo's artifacts; the catalogue leaves them out while the demo is on.
    const list = demo && artifact.namespace === DEMO_NAMESPACE ? '/demo' : '/'
    const kind = { 'text/html': 'HTML', 'text/markdown': 'Markdown', 'application/geo+json': 'GeoJSON' }[
        shown?.content_type ?? 'text/html'
    ]
    // The margin holds the threads: neither a comparison's changes nor the reader's own.
    const commenting = comparing === null && !editing.on
    const activeThread = threads.find((t) => t.id === active)
    const threadsTitle = activeThread || draft ? 'Comments' : ''
    const marginTitle = comparing === null || activeThread ? threadsTitle : 'Changes'
    // On a narrow screen "comment" would cover what is above a control, which may be the next one pressed: it goes to
    // the foot of the screen, and names it.
    const named = narrow && selection ? selection.selected.label : null
    const sheetTitle = editing.on ? 'Editing' : marginTitle
    return (
        <>
            <Header
                provenance={
                    <>
                        <span className="long">{artifact.namespace} &middot; </span>
                        <b>
                            {from === null ? (
                                artifact.title
                            ) : (
                                <Link
                                    to={list}
                                    search={{ origin: { [from[0]]: from[1] } }}
                                    title={`Every artifact from ${from[1]}`}
                                >
                                    {from[1]}
                                </Link>
                            )}
                        </b>
                    </>
                }
            />
            <nav className="toolbar" aria-label="Versions and threads">
                {board.data && boardFrame ? (
                    <Link
                        to="/b/$boardId"
                        params={{ boardId: board.data.board.id }}
                        className="pill back"
                        aria-label={`Back to ${board.data.board.title}`}
                    >
                        <span className="long">&larr; {board.data.board.title}</span>
                        <span className="short">&larr; Board</span>
                    </Link>
                ) : null}
                <div ref={versionsRef} className="versions">
                    <span className="label long">Version</span>
                    {versions.map((v) => (
                        <Link
                            key={v.n}
                            to="/a/$artifactId"
                            params={{ artifactId: artifact.id }}
                            search={{ ...(v.n === artifact.latest_version ? {} : { v: v.n }), ...framed }}
                            resetScroll={false}
                            className="pill"
                            data-current={v.n === version ? '' : undefined}
                            activeOptions={{ includeSearch: true }}
                            aria-label={`Version ${v.n}`}
                            title={v.note || undefined}
                        >
                            {roman(v.n)}
                        </Link>
                    ))}
                </div>
                <div className="toolbar-right">
                    {version > 1 ? (
                        <button
                            type="button"
                            className="pill"
                            aria-pressed={comparing !== null}
                            onClick={() => {
                                setDraft(null)
                                setHover(null)
                                // On a narrow screen the summary opens in the sheet; on a wide one it heads the margin.
                                setActive(comparing === null && narrow ? SUMMARY : null)
                                followed.current = artifact.latest_version
                                turnTo(comparing === null ? { ...here, changes: version - 1 } : here)
                            }}
                        >
                            Changes
                        </button>
                    ) : null}
                    {takesEdits ? (
                        <button
                            ref={toggleRef}
                            type="button"
                            className="pill"
                            aria-pressed={editing.on}
                            onClick={toggleEditing}
                        >
                            Edit
                            {editing.unsent > 0 ? (
                                <span className="text-accent tabular-nums">
                                    {' '}
                                    {editing.unsent}
                                    <span className="long"> unsent</span>
                                </span>
                            ) : null}
                        </button>
                    ) : null}
                    {commenting && freshIds.length > 0 ? (
                        <button type="button" className="pill text-accent" onClick={nextFresh}>
                            {freshIds.length} new
                        </button>
                    ) : null}
                    {commenting && goneOpen.length > 0 ? (
                        <button
                            type="button"
                            className="pill text-accent"
                            onClick={() => {
                                const first = goneOpen[0]
                                if (first) {
                                    activate(first.id)
                                    noteOf(railRef.current, first.id)?.scrollIntoView({
                                        block: 'center',
                                        behavior: 'smooth',
                                    })
                                }
                            }}
                        >
                            <span className="long">{count(goneOpen.length, 'note')} on passages since removed</span>
                            <span className="short">{goneOpen.length} removed</span>
                        </button>
                    ) : null}
                    {writable && !editing.on && isMap && touch && 'geolocation' in navigator ? (
                        <button type="button" className="pill" disabled={locating} onClick={commentHere}>
                            <span className="long">{locating ? 'Finding you…' : 'Comment where you are'}</span>
                            <span className="short">{locating ? 'Finding…' : 'Here'}</span>
                        </button>
                    ) : null}
                    {writable && !editing.on ? (
                        <button type="button" className="pill" onClick={() => startDraft(null)}>
                            <span className="long">Comment on the page</span>
                            <span className="short">Comment</span>
                        </button>
                    ) : null}
                    {commenting ? (
                        <div className="filters">
                            <button
                                type="button"
                                className="pill"
                                aria-pressed={!showResolved}
                                onClick={() => {
                                    setShowResolved(false)
                                    if (narrow && active === null) {
                                        step(1)
                                    }
                                }}
                            >
                                Open <span className="tabular-nums">{open}</span>
                            </button>
                            <button
                                type="button"
                                className="pill"
                                aria-pressed={showResolved}
                                onClick={() => setShowResolved(true)}
                            >
                                All
                            </button>
                        </div>
                    ) : null}
                </div>
            </nav>
            <PresenceLine present={present} numberOf={(id) => (commenting ? (numbers.get(id) ?? null) : null)} />
            <PageErrorsLine errors={pageErrors} />
            {held && editing.sent && !editing.on ? (
                <HeldLine held={held} changes={editing.sent.changes} onOpen={openSent} />
            ) : null}
            {offer && latest && comparing === null && !editing.on ? (
                <SinceLine
                    read={offer.read}
                    versions={versions.filter((v) => v.n > offer.read && v.n <= offer.through)}
                    onShow={() => showSince(offer.read)}
                />
            ) : null}
            {signedIn && comparing === null && stranded !== null ? (
                <p className="older">
                    {left === 1 ? '1 change of yours, not sent, is' : `${left} changes of yours, not sent, are`} on
                    version {roman(stranded)}.{' '}
                    <button type="button" className="link" onClick={() => takeEdits(stranded)}>
                        Take {left === 1 ? 'it' : 'them'} to version {roman(artifact.latest_version)}
                    </button>
                </p>
            ) : null}
            {latest || stranded === version ? null : (
                <p className="older">
                    This is version {roman(version)}. Comments go on the latest,{' '}
                    <Link
                        to="/a/$artifactId"
                        params={{ artifactId: artifact.id }}
                        search={framed}
                        resetScroll={false}
                        className="link"
                    >
                        version {roman(artifact.latest_version)}
                    </Link>
                    .
                </p>
            )}
            {comparing === null ? null : (
                <nav className="compare-bar" aria-label="What changed">
                    <span className="long">Changes since version</span>
                    <span className="short">Since</span>
                    {versions
                        .filter((v) => v.n < version)
                        .map((v) => (
                            <Link
                                key={v.n}
                                to="/a/$artifactId"
                                params={{ artifactId: artifact.id }}
                                search={{ ...here, changes: v.n }}
                                resetScroll={false}
                                className="pill"
                                data-current={v.n === comparing ? '' : undefined}
                                aria-label={`Since version ${String(v.n)}`}
                            >
                                {roman(v.n)}
                            </Link>
                        ))}
                    {comparison ? (
                        <button
                            type="button"
                            className="action action-primary"
                            onClick={() => {
                                activate(SUMMARY)
                                noteOf(railRef.current, SUMMARY)?.scrollIntoView({
                                    block: 'center',
                                    behavior: 'smooth',
                                })
                            }}
                        >
                            {tally(comparison)}
                        </button>
                    ) : (
                        <span>{comparisonResult.error ? comparisonResult.error.message : 'Comparing…'}</span>
                    )}
                    {comparing === version - 1 ? (
                        shown?.note ? (
                            <span className="compare-note">{shown.note}</span>
                        ) : null
                    ) : between.some((v) => v.note) ? (
                        <div className="compare-notes">
                            <VersionNotes versions={between} />
                        </div>
                    ) : null}
                </nav>
            )}
            {decisions.length > 0 ? (
                <section ref={askedRef} className="decisions" aria-label="Decisions">
                    {decisions.map((d) => (
                        <DecisionCard
                            key={d.id}
                            decision={d}
                            account={account}
                            open={shownWhole(d)}
                            onToggle={() => setToggled({ ...toggled, [d.id]: !shownWhole(d) })}
                            onLight={(o) => setHover(o ? passageId(d, o) : null)}
                            onShow={(o) => {
                                setHover(passageId(d, o))
                                if (o.place && !places[passageId(d, o)]) {
                                    // Its map is not drawn yet, or the place is off it: to the map, which pans to it.
                                    frameRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
                                } else {
                                    scrollToPassage(passageId(d, o))
                                }
                                if (o.place) {
                                    show(passageId(d, o))
                                }
                            }}
                        />
                    ))}
                </section>
            ) : null}
            <main className="stage" data-framed={boardFrame ? '' : undefined}>
                <div
                    className="sheet"
                    style={boardFrame ? { maxWidth: `${String(boardFrame.width + 2)}px` } : undefined}
                >
                    <p className="label">
                        <span>
                            {artifact.title} &middot; {boardFrame ? boardFrame.label : kind}
                        </span>
                        <span>{shown ? `Published ${ago(shown.created_at)}` : null}</span>
                    </p>
                    <div style={laid.version === version ? undefined : { minHeight: `${laid.height}px` }}>
                        <Frame
                            key={version}
                            src={`/content/${encodeURIComponent(artifact.id)}/${version}`}
                            title={artifact.title}
                            marks={marks}
                            active={comparing !== null && active === besideThread?.id ? null : markOf(active)}
                            hover={markOf(hover)}
                            theme={theme}
                            frameRef={frameRef}
                            onMessage={onBridge}
                        />
                    </div>
                </div>
                <aside ref={railRef} className="rail" aria-label={editing.on ? 'Editing' : 'Comments'}>
                    {narrow ? (
                        <div className="sheet-head">
                            <span className="label">{sheetTitle}</span>
                            {editing.on && editing.unsent > 0 ? (
                                <button type="button" className="action action-primary" onClick={editing.toTray}>
                                    Review {count(editing.unsent, 'change')}
                                </button>
                            ) : null}
                            <button type="button" className="action" onClick={editing.on ? toggleEditing : close}>
                                Close
                            </button>
                        </div>
                    ) : null}
                    {editing.on ? (
                        <EditPanel panel={editing.panel} present={present} held={held} onOpen={openSent} />
                    ) : null}
                    {comparing === null ? null : (
                        <>
                            {comparison ? (
                                <ChangesSummary
                                    comparison={comparison}
                                    threads={threads}
                                    since={since}
                                    active={active === SUMMARY}
                                    onOpenThread={openThread}
                                />
                            ) : null}
                            {[...unplacedChanges, ...placedChanges].map((change) => (
                                <ChangeNote
                                    key={change.id}
                                    change={change}
                                    active={active === change.id}
                                    hovered={hover === change.id}
                                    onActivate={() => openChange(change.id)}
                                    onHover={(on) => setHover(on ? change.id : null)}
                                />
                            ))}
                        </>
                    )}
                    {commenting && threads.length === 0 && !draft && !narrow ? (
                        <p className="rail-empty">
                            {writable
                                ? 'No comments yet. Select words in the page to comment on them.'
                                : 'No comments yet.'}
                        </p>
                    ) : null}
                    {(commenting ? [...unplaced, ...anchored, ...stood] : besideThread ? [besideThread] : []).map((t) =>
                        note(t),
                    )}
                    {draft ? note(draft) : null}
                    <div ref={goneRef} className="gone">
                        {commenting && gone.length > 0 ? <p className="gone-title">Not in this version</p> : null}
                        {commenting ? gone.map((t) => note(t)) : null}
                    </div>
                </aside>
            </main>
            {detail.owned ? (
                <footer className="mx-auto max-w-295 px-5 pb-16 sm:px-8">
                    {archiving ? (
                        <p className="font-ui text-sm">
                            Archive this artifact? It leaves lists and boards for everyone. You can undo this or restore
                            it from Archived.{' '}
                            <button
                                type="button"
                                className="action action-primary"
                                disabled={archive.isPending}
                                onClick={() => {
                                    archive.mutate([artifact.id], {
                                        onError: (error) => {
                                            setArchiving(false)
                                            const said =
                                                error instanceof ApiError ? error.message : 'try again in a moment.'
                                            setToast({ text: `Not archived: ${said}` })
                                        },
                                    })
                                }}
                            >
                                Archive
                            </button>{' '}
                            <button type="button" className="action" onClick={() => setArchiving(false)}>
                                Keep it
                            </button>
                        </p>
                    ) : (
                        <button type="button" className="action" onClick={() => setArchiving(true)}>
                            Archive this artifact
                        </button>
                    )}
                </footer>
            ) : null}
            {selection && writable && !draft && !editing.on ? (
                <button
                    type="button"
                    className={named === null ? 'add' : 'add add-named'}
                    style={named === null ? { top: `${selection.top}px`, left: `${selection.left}px` } : undefined}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => commentOn(selection.selected)}
                >
                    {named === null ? 'comment' : `comment on “${named}”`}
                </button>
            ) : null}
            {/* Said once, as a version lands: the steps to them change as the reader scrolls, and are not read out. */}
            <output className="sr-only">{outside?.said}</output>
            {toast || steps.length > 0 ? (
                <div className="toast">
                    {toast ? (
                        <output>
                            <span>{toast.text}</span>
                            {toast.undo ? (
                                <button
                                    type="button"
                                    className="action action-primary"
                                    onClick={() => {
                                        setToast(null)
                                        toast.undo?.()
                                    }}
                                >
                                    {toast.label ?? 'Undo'}
                                </button>
                            ) : null}
                        </output>
                    ) : null}
                    {steps.length > 0 ? (
                        <nav className="steps" aria-label="Changes out of view">
                            {steps.map(({ way, arrow, ids }) => (
                                <button
                                    key={way}
                                    type="button"
                                    className="action action-primary"
                                    onClick={() => {
                                        // Not to one of the version before, as another's changes come.
                                        if (placedAll) {
                                            goToChange(ids[0] ?? SUMMARY)
                                        }
                                    }}
                                >
                                    <span aria-hidden="true">{arrow}</span> {ids.length} {way}
                                </button>
                            ))}
                        </nav>
                    ) : null}
                </div>
            ) : null}
        </>
    )
}

/** How the page goes to what its reader asked for: over a moment, or at once under reduced motion. */
function glide(): ScrollBehavior {
    return globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
}

/** Whether the keyboard is in the artifact's frame, kept current: the browser's `:focus` is not of a frame it is in. */
function useInFrame(): boolean {
    return useSyncExternalStore(
        (listener) => {
            const heard = ['focus', 'blur', 'focusin'] as const
            heard.forEach((name) => globalThis.addEventListener(name, listener))
            return () => heard.forEach((name) => globalThis.removeEventListener(name, listener))
        },
        () => document.activeElement?.classList.contains('exhibit') === true,
        () => false,
    )
}

/** Whether a media query matches, kept current. */
function useMedia(query: string): boolean {
    return useSyncExternalStore(
        (listener) => {
            const media = globalThis.matchMedia(query)
            media.addEventListener('change', listener)
            return () => media.removeEventListener('change', listener)
        },
        () => globalThis.matchMedia(query).matches,
        () => false,
    )
}

/** What the page threw as it ran, said in a line over the margin, with whether its agent has read it. */
function PageErrorsLine({ errors }: { errors: RecordedError[] }) {
    const [first] = errors
    if (first === undefined) {
        return null
    }
    const told = errors.every((error) => error.told_at !== null)
    const what = first.kind === 'refused' ? 'had a load refused' : 'hit a script error'
    const more = errors.length > 1 ? ` and ${count(errors.length - 1, 'more')}` : ''
    return (
        <output className="page-errors">
            This page {what} as it ran: &ldquo;{first.message}&rdquo;{more}.{' '}
            {told ? 'Its agent has been told.' : 'Its agent is told when it next looks.'}
        </output>
    )
}

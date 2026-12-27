import { useLayoutEffect, useRef, useState } from 'react'

import { Composer } from '@/components/composer'
import { PresenceDot } from '@/components/presence'
import { SignInLink } from '@/components/sign-in'
import type { MapPlace } from '@/bridge/protocol'
import type { Account, Comment, Present, Thread } from '@/lib/api'
import { ago, roman } from '@/lib/format'
import { doing } from '@/lib/presence'
import { leftSaid, steps } from '@/lib/receipts'

/** A thread as the margin shows it, and what the reader can do with it. */
export interface ThreadNoteProps {
    /** The thread, or a draft's (no id on the server yet, no comments). */
    thread: Thread | Draft
    /** Its number in the margin, or null. */
    n: number | null
    /** Whether it is the active thread. */
    active: boolean
    /** Whether it or its passage is hovered. */
    hovered: boolean
    /** Whether it has news for the reader on this visit. */
    fresh?: boolean
    /** The agents at work on it, any that has gone quiet among them. */
    working?: readonly Present[]
    /** Whether it is in the sheet of a narrow screen, which grows upward, and not the margin, which grows down. */
    sheet: boolean
    /** Whether its passage is gone from the version shown. */
    gone: boolean
    /** The version shown. */
    version: number
    /** The signed-in person, who may reply, or null for a reader who may not. */
    account: Account | null
    /** Whether new comments may be made here: false while an older version is shown. */
    writable: boolean
    /** Make it the active thread. */
    onActivate: () => void
    /** The pointer came onto it, or left it. */
    onHover: (on: boolean) => void
    /** The reply the reader is writing in it: kept by the page, as the note may move in the margin under them. */
    reply?: string | undefined
    /** The page is still waiting for the answer to a send, even across a restore. */
    sending: boolean
    /** Hear the reply as it is typed. */
    onType?: (reply: string) => void
    /** Close it, or drop the draft. */
    onClose: () => void
    /** Send a reply, or a draft's first comment. */
    onReply: (body: string) => Promise<unknown>
    /** Resolve it, or reopen it. */
    onResolve: (resolved: boolean) => void
    /** Change a comment of the reader's own. */
    onEdit: (commentId: string, body: string) => Promise<unknown>
    /** Delete a comment of the reader's own. */
    onDelete: (commentId: string) => void
}

/** A thread not yet sent: its passage, and the composer for its first comment. */
export interface Draft {
    /** Always `draft`. */
    id: 'draft'
    /** The passage, or null for the whole artifact; for a place on a map, the place's words. */
    anchor: Thread['anchor']
    /** The place on a map, or null for words or the whole artifact. */
    place: MapPlace | null
    /** What the frame knows it by, and no draft before it: where one of those was is not where this one is. */
    mark: string
    /** The top of what the reader selected, from the frame document's top, where its note starts; else unset. */
    top?: number
    /** Always `draft`. */
    state: 'draft'
    /** The words it starts with: an answer, or the label of an element with no words of its own. */
    body?: string
    /** Whether it is an answer the page's own controls gave (ui/DESIGN.md, "Answers"), which a new one replaces. */
    answer?: boolean
}

/**
 * One thread in the margin: no box, the author's name in small caps, then the text inline; an agent's comment says
 * whose agent it is (ui/DESIGN.md, "Threads").
 */
export function ThreadNote(props: ThreadNoteProps) {
    const { thread, n, active, hovered } = props
    const draft = thread.state === 'draft'
    const classes = ['thread', active ? 'is-active' : '', hovered ? 'is-hover' : ''].filter(Boolean).join(' ')
    return (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- hover only lights the passage
        <section
            className={classes}
            data-id={thread.id}
            data-state={thread.state}
            tabIndex={-1}
            aria-label={draft ? 'New comment' : `Thread${n === null ? '' : ` ${n}`}`}
            onMouseEnter={() => props.onHover(true)}
            onMouseLeave={() => props.onHover(false)}
        >
            {n === null ? null : <span className="thread-n">{n}</span>}
            {active || draft ? (
                <Body {...props} />
            ) : (
                <button type="button" className="thread-open" onClick={props.onActivate}>
                    <Body {...props} />
                </button>
            )}
        </section>
    )
}

function Body(props: ThreadNoteProps) {
    const { thread, active, gone, version, account, writable, fresh, working = [], sheet } = props
    if (thread.state === 'draft') {
        return <DraftBody {...props} />
    }
    // Work under way comes first, whichever of the two the page read last; but what comes of a comment that was left
    // says more than that its agent has gone quiet.
    const left = working.some((p) => !p.quiet) ? null : thread.receipt?.left
    const atWork = <AtWork agents={left ? [] : working} />
    // In the margin, past the reply of the thread the reader has open: above it, an agent that comes, changes its note,
    // or goes would move the field under the reader's hands.
    const past = active && !sheet
    return (
        <>
            {fresh ? <span className="thread-new">New</span> : null}
            {gone ? (
                <>
                    <span className="gone-note">
                        On version {roman(thread.anchored_version)}. The passage is not in version {roman(version)}.
                    </span>
                    {thread.anchor ? <span className="gone-quote">{thread.anchor.exact}</span> : null}
                </>
            ) : null}
            <span className="comments">
                {thread.comments.map((comment) => (
                    <CommentLine
                        key={comment.id}
                        comment={comment}
                        mine={account?.id === comment.author.id}
                        active={active}
                        onEdit={(body) => props.onEdit(comment.id, body)}
                        onDelete={() => props.onDelete(comment.id)}
                    />
                ))}
            </span>
            {left ? (
                <span className="left-note">{leftSaid(left)}</span>
            ) : thread.receipt && thread.state === 'open' ? (
                <span
                    className="receipt"
                    aria-label={steps(thread.receipt)
                        .map((s) => s.said)
                        .join('; ')}
                >
                    {steps(thread.receipt).map((s) => (
                        <span key={s.label} title={s.said} data-reached={s.reached ? '' : undefined}>
                            {s.label}
                        </span>
                    ))}
                </span>
            ) : null}
            {past ? null : atWork}
            {thread.state === 'resolved' ? <span className="resolved-note">Resolved</span> : null}
            {active ? <Actions {...props} thread={thread} writable={writable} /> : null}
            {past ? atWork : null}
        </>
    )
}

/** The agents at work on a thread, a line for each. */
function AtWork({ agents }: { agents: readonly Present[] }) {
    const ref = useRef<HTMLSpanElement>(null)
    const height = useRef(0)
    const fraction = useRef(0)
    useLayoutEffect(() => {
        const lines = ref.current
        const was = height.current
        height.current = lines?.getBoundingClientRect().height ?? 0
        const sheet = lines?.closest('.rail')
        if (
            !lines ||
            !sheet ||
            was === height.current ||
            !lines.parentElement?.querySelector('.at-work ~ * textarea:focus')
        ) {
            return
        }
        // The sheet of a narrow screen grows upward, so what is below these lines stays, until it is as tall as it
        // gets: then it is scrolled by what they pushed the field of the reply being written. That of a comment being
        // edited is above them, and is not pushed.
        const now = lines.getBoundingClientRect().bottom
        lines.style.height = `${String(was)}px`
        const before = lines.getBoundingClientRect().bottom
        lines.style.height = ''
        // The lines can grow by half a pixel. Carry the rounding so removing them puts the reply back.
        const wanted = sheet.scrollTop + now - before + fraction.current
        sheet.scrollTop = wanted
        const missed = wanted - sheet.scrollTop
        fraction.current = Math.abs(missed) <= 0.5 ? missed : 0
    })
    return (
        <span ref={ref} className="at-work">
            {agents.map((agent) => (
                <span key={agent.author.id} className="working">
                    <PresenceDot quiet={agent.quiet} />
                    <span className="who">{agent.author.display_name}</span> {doing(agent)}
                    {agent.note && !agent.quiet ? <span className="presence-note">: {agent.note}</span> : null}
                </span>
            ))}
        </span>
    )
}

function DraftBody({ thread, onReply, onClose }: ThreadNoteProps) {
    const [body, answer] = thread.state === 'draft' ? [thread.body, thread.answer === true] : [undefined, false]
    return (
        <>
            {thread.anchor ? null : <span className="gone-note text-muted">On the whole page</span>}
            {answer ? <span className="gone-note text-muted">Your answer, from the page</span> : null}
            <Composer
                // A new answer to the question replaces the words the last one started with.
                key={body ?? ''}
                placeholder={thread.anchor ? 'Comment on this passage' : 'Comment on the page'}
                submitLabel="Comment"
                initial={body}
                focused="still"
                onSubmit={onReply}
                onCancel={onClose}
            />
        </>
    )
}

function Actions(props: ThreadNoteProps & { thread: Thread }) {
    const { thread, account, writable, reply, onType, onReply, onResolve, onClose } = props
    if (!account) {
        return (
            <div className="actions">
                <SignInLink className="action action-primary">Sign in to reply</SignInLink>
            </div>
        )
    }
    const resolved = thread.state === 'resolved'
    return (
        <>
            {/* An agent may resolve it while the reader is writing, whose field is theirs still. */}
            {writable && (!resolved || reply !== undefined) ? (
                <Composer
                    placeholder="Reply"
                    submitLabel="Reply"
                    initial={reply}
                    sending={props.sending}
                    focused={reply ? 'still' : false}
                    onType={onType}
                    onSubmit={onReply}
                    onCancel={onClose}
                />
            ) : null}
            <div className="actions">
                <button type="button" className="action" onClick={() => onResolve(!resolved)}>
                    {resolved ? 'Reopen' : 'Resolve'}
                </button>
            </div>
        </>
    )
}

function CommentLine(props: {
    comment: Comment
    mine: boolean
    active: boolean
    onEdit: (body: string) => Promise<unknown>
    onDelete: () => void
}) {
    const { comment, mine, active } = props
    const [editing, setEditing] = useState(false)
    const { author } = comment
    const deleted = comment.deleted_at !== null
    return (
        <span className={author.kind === 'agent' ? 'comment is-agent' : 'comment'}>
            <span className="who">{author.display_name}</span>
            {author.kind === 'agent' ? (
                <em className="agent-badge">
                    (Agent{author.on_behalf_of_name ? `, for ${author.on_behalf_of_name}` : ''})
                </em>
            ) : null}{' '}
            {editing ? (
                <Composer
                    placeholder="Edit"
                    submitLabel="Save"
                    initial={comment.body}
                    focused
                    onSubmit={(body) => props.onEdit(body).then(() => setEditing(false))}
                    onCancel={() => setEditing(false)}
                />
            ) : (
                <>
                    {deleted ? (
                        <span className="text-muted italic">Deleted.</span>
                    ) : (
                        <span className="body">{comment.body}</span>
                    )}
                    <span className="when">
                        {' '}
                        {ago(comment.created_at)}
                        {comment.edited_at && !deleted ? ', edited' : ''}
                    </span>
                    {mine && active && !deleted ? (
                        <span className="mine">
                            <button type="button" className="action" onClick={() => setEditing(true)}>
                                Edit
                            </button>
                            <button type="button" className="action" onClick={props.onDelete}>
                                Delete
                            </button>
                        </span>
                    ) : null}
                </>
            )}
        </span>
    )
}

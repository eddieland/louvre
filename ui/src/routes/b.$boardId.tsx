import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { useEffect } from 'react'

import { ArchivedLink, ArchiveOne } from '@/components/archived'
import { BoardCanvas } from '@/components/board'
import type { CanvasFrame } from '@/components/board'
import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { SignInLink } from '@/components/sign-in'
import { ApiError, boardQuery, THREADS_POLL, useArchive, useRestore } from '@/lib/api'
import type { BoardFrame } from '@/lib/api'
import { lastSeen, saw } from '@/lib/seen'
import { useWatch } from '@/lib/watch'

/** A board's page: its frames on a canvas to pan and zoom, each opened to read whole (ui/DESIGN.md, "Boards"). */
export const Route = createFileRoute('/b/$boardId')({
    component: BoardPage,
})

function BoardPage() {
    const { boardId } = Route.useParams()
    return <Reading key={boardId} boardId={boardId} />
}

function Reading({ boardId }: { boardId: string }) {
    const archive = useArchive()
    const restore = useRestore()
    // Read again while it is shown, so each frame moves to a version its agent publishes (ui/DESIGN.md, "Boards").
    const board = useQuery({ ...boardQuery(boardId), refetchInterval: THREADS_POLL })
    useWatch('board', boardId, board.error ? null : board.data?.watch)
    const frames = board.data && 'frames' in board.data ? board.data.frames : undefined
    useEffect(() => {
        // What the board first showed is what a later version is new since.
        for (const { artifact } of frames ?? []) {
            if (lastSeen(artifact.id) === null) {
                saw(artifact.id, artifact.latest_version)
            }
        }
    }, [frames])
    // One already on the screen stays there while the server is away, and only a refusal takes it from its reader.
    const refused = board.error instanceof ApiError && board.error.status < 500
    if (board.error && (refused || !board.data)) {
        const missing = board.error instanceof ApiError && board.error.status === 404
        const signIn = board.error instanceof ApiError && board.error.status === 401
        return (
            <>
                <Header />
                <Notice title={missing ? 'No such board' : signIn ? 'Sign in to see this' : 'It did not load'}>
                    <p>{missing ? 'The link may be mistyped.' : board.error.message}</p>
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
    // Revalidate before displaying a cached board that may have since been put away.
    if (!board.data || !board.isFetchedAfterMount) {
        return <Header />
    }
    if ('archived' in board.data) {
        return (
            <>
                <Header />
                <ArchivedLink entry={board.data.archived} receipt={archive.data} restore={restore} />
            </>
        )
    }
    const { title, namespace, owned } = board.data.board
    return (
        <BoardCanvas
            title={title}
            actions={owned ? <ArchiveOne kind="board" id={boardId} archive={archive} restore={restore} /> : null}
            namespace={namespace}
            hint="Drag to move, scroll or pinch to zoom, and open a frame to read it and comment."
            frames={board.data.frames.map((frame) => onCanvas(boardId, frame))}
        />
    )
}

/** A frame of a stored board, on the canvas: its artifact's latest version, opened on the artifact's page. */
function onCanvas(boardId: string, frame: BoardFrame): CanvasFrame {
    const { artifact } = frame
    const seen = lastSeen(artifact.id)
    return {
        ...frame,
        title: artifact.title,
        src: `/content/${encodeURIComponent(artifact.id)}/${String(artifact.latest_version)}`,
        openThreads: artifact.open_threads,
        opens: {
            artifactId: artifact.id,
            boardId,
            since: seen !== null && seen < artifact.latest_version ? seen : null,
        },
    }
}

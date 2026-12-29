import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { Catalogue, NeedsDatabase } from '@/components/catalogue'
import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { SignIn } from '@/components/sign-in'
import { Footer } from '@/components/site'
import { archivedQuery, sessionQuery } from '@/lib/api'
import { catalogueSearch } from '@/lib/search'
import { usePageTitle } from '@/lib/title'

/** The catalogue: every artifact the reader reaches but the demo's, newest first (ui/DESIGN.md, "Catalogue"). */
export const Route = createFileRoute('/')({
    validateSearch: catalogueSearch,
    component: Home,
})

function Home() {
    const { origin, q } = Route.useSearch()
    const session = useQuery(sessionQuery)
    usePageTitle()
    return (
        <>
            <Header />
            <main>{body()}</main>
            <Footer />
        </>
    )

    function body() {
        if (!session.data) {
            return null
        }
        if (!session.data.configured) {
            return <NeedsDatabase />
        }
        const demo = session.data.demo ? (
            <p>
                The{' '}
                <Link to="/demo" className="link">
                    demo
                </Link>{' '}
                shows Louvre with pages already published, to anyone, without signing in.
            </p>
        ) : undefined
        if (session.data.account === null) {
            return (
                <Notice title="Sign in to read">
                    <p>Louvre holds the pages agents publish for people to read and comment on.</p>
                    {demo}
                    <SignIn />
                </Notice>
            )
        }
        return (
            <Catalogue
                key={JSON.stringify([origin, q])}
                origin={origin}
                query={q}
                title="Artifacts"
                after={demo}
                empty={<Empty personal={session.data.personal} demo={demo} />}
            />
        )
    }
}

/** Only an empty catalogue needs to look in the archive, to tell it apart from a reader's first visit. */
function Empty({ personal, demo }: { personal: boolean; demo: ReactNode }) {
    const archived = useQuery(archivedQuery)
    if (archived.isPending) {
        return null
    }
    if (archived.error || archived.data.artifacts.length > 0 || archived.data.boards.length > 0) {
        return (
            <Notice title="No active artifacts">
                <p>
                    You can bring back a page or a board from{' '}
                    <Link className="link" to="/archived">
                        Archived
                    </Link>
                    .
                </p>
            </Notice>
        )
    }
    return (
        <Notice title="Nothing published yet">
            {personal ? <FirstPage /> : <MintFirst />}
            {demo}
        </Notice>
    )
}

/** What to do first in a personal instance, which connects agents itself: what `louvre up` ends by saying. */
function FirstPage() {
    return (
        <>
            <p className="text-ink">
                Restart your agent, then ask it to publish a page to Louvre. The page appears here by itself.
            </p>
            <p>
                <code>louvre up</code> connects the agents it finds on the machine Louvre runs on. If yours is not
                connected, run it again there.
            </p>
        </>
    )
}

/** What to do first in a deployment, where an agent needs a token. */
function MintFirst() {
    return (
        <p>
            Agents publish here through Louvre&rsquo;s MCP server. Mint a token for one on the{' '}
            <Link to="/tokens" className="link">
                Tokens
            </Link>{' '}
            page, and what it publishes appears here by itself.
        </p>
    )
}

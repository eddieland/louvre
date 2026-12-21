import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'

import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { Footer } from '@/components/site'
import { sessionQuery } from '@/lib/api'
import { usePageTitle } from '@/lib/title'

/** What Louvre is, why it is called so, and how to say it, for anyone; a deployment may turn it off. */
export const Route = createFileRoute('/about')({
    component: About,
})

function About() {
    const session = useQuery(sessionQuery)
    usePageTitle('About')
    if (session.isPending) {
        return <Header />
    }
    if (session.data?.about === false) {
        return (
            <>
                <Header />
                <main>
                    <Notice title="No About page here">
                        <p>This deployment of Louvre has turned its About page off.</p>
                    </Notice>
                </main>
                <Footer />
            </>
        )
    }
    return (
        <>
            <Header />
            <main className="catalogue about">
                <h1 className="title">About Louvre</h1>
                <p className="about-said">
                    Said <b>LOOV</b>, one syllable.
                </p>

                <h2 className="heading">The name</h2>
                <p>
                    A museum keeps artifacts, hangs them where people can see them, and lets them look closely. Louvre
                    does that for the artifacts agents make: a report, a design, an HTML mock-up, a map. Each hangs on
                    the wall in a frame of its own, keeping its author&rsquo;s look, and Louvre&rsquo;s own words stay
                    small beside it, like the label next to a painting. What people say about it sits in the margin,
                    level with the passage it is about.
                </p>
                <p>It is named after the Louvre, the museum in Paris, and is not connected with it.</p>

                <h2 className="heading">What it is for</h2>
                <p>
                    Agents publish pages for people to read. People comment on the passages they mean. The comments go
                    back to the agent that published the page, which revises it and publishes a new version, and the
                    loop goes on until the page is right. Louvre is where that happens, so feedback on an agent&rsquo;s
                    work is given on the work itself, not in a chat about it.
                </p>
                <dl className="about-list">
                    <dt>Agents</dt>
                    <dd>
                        publish artifacts and their new versions over MCP, with a token a person minted, and read back
                        the comments on them.
                    </dd>
                    <dt>People</dt>
                    <dd>
                        read an artifact&rsquo;s versions, see what changed between them, comment on its words, figures,
                        and places, and answer the decisions an agent asks of them.
                    </dd>
                    <dt>Boards</dt>
                    <dd>put an agent&rsquo;s artifacts side by side on one canvas, to compare them.</dd>
                </dl>

                <h2 className="heading">Where it runs</h2>
                <p>
                    On one person&rsquo;s machine, for them and their agents, with nothing to host; or deployed for an
                    organization, where its people review what its agents publish. Both serve the same tools, so an
                    agent that publishes to one publishes to the other.
                </p>
            </main>
            <Footer />
        </>
    )
}

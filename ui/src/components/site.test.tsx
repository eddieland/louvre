import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { Colophon, Words } from './site'

describe('the owner’s words', () => {
    afterEach(cleanup)

    it('draws markup as its text, never as elements', () => {
        const { container } = render(<Words paragraphs={[[{ text: '<script>alert(1)</script> <b>bold</b>' }]]} />)

        expect(container.querySelector('script, b')).toBeNull()
        expect(container.textContent).toBe('<script>alert(1)</script> <b>bold</b>')
    })

    it('sets each run as the owner marked it, a paragraph each', () => {
        const { container } = render(
            <Words
                paragraphs={[
                    [
                        { text: 'Ask in ' },
                        { text: '#louvre', strong: true },
                        { text: ', or ' },
                        { text: 'mail', em: true },
                    ],
                    [{ text: 'lvt_', code: true }, { text: ' tokens\nlast' }],
                ]}
            />,
        )

        const paragraphs = container.querySelectorAll('p')
        expect(paragraphs).toHaveLength(2)
        expect(paragraphs[0]?.innerHTML).toBe('Ask in <strong>#louvre</strong>, or <em>mail</em>')
        expect(paragraphs[1]?.innerHTML).toBe('<code>lvt_</code> tokens\nlast')
    })

    it('opens another site’s link in a tab of its own, and Louvre’s in place', () => {
        const { container } = render(
            <Words
                paragraphs={[
                    [
                        { text: 'policy', href: 'https://acme.test/policy', strong: true },
                        { text: ' ' },
                        { text: 'inbox', href: '/inbox' },
                    ],
                ]}
            />,
        )

        const [away, own] = container.querySelectorAll('a')
        expect(away?.getAttribute('href')).toBe('https://acme.test/policy')
        expect(away?.getAttribute('target')).toBe('_blank')
        expect(away?.getAttribute('rel')).toBe('noopener noreferrer')
        expect(away?.innerHTML).toBe('<strong>policy</strong>')
        expect(own?.getAttribute('href')).toBe('/inbox')
        expect(own?.hasAttribute('target')).toBe(false)
    })

    it('draws nothing when the owner says nothing', () => {
        const { container } = render(<Words paragraphs={[]} />)

        expect(container.innerHTML).toBe('')
    })
})

describe('the footer', () => {
    afterEach(cleanup)

    it('links to about Louvre, then its source in a tab of its own, after the owner’s words', () => {
        const { container } = render(
            <Colophon footer={[[{ text: 'Help: #louvre' }]]} source="https://github.com/eddieland/louvre" about />,
        )

        const paragraphs = container.querySelectorAll('footer > div > p, footer > p')
        expect([...paragraphs].map((p) => p.textContent)).toEqual([
            'Help: #louvre',
            'About Louvre · Louvre’s source, on GitHub',
        ])
        const [about, source] = container.querySelectorAll('a')
        expect(about?.getAttribute('href')).toBe('/about')
        expect(about?.hasAttribute('target')).toBe(false)
        expect(source?.getAttribute('href')).toBe('https://github.com/eddieland/louvre')
        expect(source?.getAttribute('target')).toBe('_blank')
        expect(source?.getAttribute('rel')).toBe('noopener noreferrer')
    })

    it('links to about Louvre alone when the source link is off', () => {
        const { container } = render(<Colophon footer={[]} source="" about />)

        expect([...container.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual(['/about'])
        expect(container.textContent).toBe('About Louvre')
    })

    it('links to the source alone when the About page is off', () => {
        const { container } = render(
            <Colophon footer={[]} source="https://github.com/eddieland/louvre" about={false} />,
        )

        expect(container.textContent).toBe('Louvre’s source, on GitHub')
    })

    it('shows the owner’s words alone when both links are off', () => {
        const { container } = render(<Colophon footer={[[{ text: 'Help: #louvre' }]]} source="" about={false} />)

        expect(container.querySelector('a')).toBeNull()
        expect(container.textContent).toBe('Help: #louvre')
    })

    it('draws nothing when there is none of them', () => {
        const { container } = render(<Colophon footer={[]} source="" about={false} />)

        expect(container.innerHTML).toBe('')
    })
})

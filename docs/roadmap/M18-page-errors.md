# M18. An agent learns how its page ran

REQUIREMENTS U3, U6, L7, D008. A page that breaks in the reader's browser tells its agent, so the person does not have
to say "the chart is blank".

- `style_check` reads a page before it is published (U6); it cannot run it. What a page's scripts throw, and what it
  tried to load and was refused by its policy (L7), shows only in the reader's browser.
- The bridge (D008) already runs in the frame. It reports the page's uncaught errors and refused loads to Louvre's
  page, which records them on the version once, each with its message and where, held to a bound; the bridge does no
  more than the artifact's own scripts could.
- An agent reads them with a tool of Louvre's (D011), `artifact_read`'s result unchanged, and
  `feedback_wait` returns when a version it published first records one. The page says, in the margin, that its agent
  has been told.
- Rendering the page for the agent, as a picture at a phone's and a laptop's size, waits on this: it needs a browser on
  the machine, and errors are most of what it would catch.

Accept: an agent publishes a page whose chart throws; the operator opens it, and the agent, waiting, learns the error
and publishes a version that draws, before the operator comments.

Status: proposed 2026-12-21, for the operator to order or strike; not started. Issues: [#120](https://github.com/eddieland/louvre/issues/120).

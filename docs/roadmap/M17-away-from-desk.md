# M17. A personal instance, away from its machine

REQUIREMENTS U4, L5, L7, D009. The owner reads and comments on a phone, and agents on their other machines publish to
the same instance, without it becoming a deployment.

- A personal instance answers on 127.0.0.1 alone, with no sign-in, since every request to it is its owner's
  (docs/DEPLOY.md). So the phone U4 designs for cannot reach it, nor an agent on another machine of theirs.
- `louvre up --listen ADDRESS` serves on one more address the owner names, such as the machine's Tailscale address.
  There a request is not its owner's until it shows so: a browser by a session from a pairing link, which `louvre
  pair` prints once, as a QR code too, and which works once and soon expires; an agent by its token, as on any
  deployment (L5). 127.0.0.1 stays as it is.
- An artifact's origin (L7, D008) and the rule on writes (D009) hold on the new address as they do on a deployment's.
- `louvre status` says which addresses answer and which browsers are paired, and `louvre pair --revoke` ends them.

Accept: the operator pairs a phone on their tailnet, reads and comments on it, and an agent on a second machine
publishes with a token; neither is reached from an address that was not named.

Status: built 2026-12-21 (#119), for the operator to accept, with pairing on every address but 127.0.0.1. Whether a
tailnet address may be trusted without pairing is still the operator's to settle; nothing here trusts one.

Issues: [#119](https://github.com/eddieland/louvre/issues/119).

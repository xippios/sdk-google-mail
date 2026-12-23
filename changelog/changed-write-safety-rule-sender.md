- `CLAUDE.md`, the instructions for an agent that works on the package, states the write
  safety rule with the sender: demo writes to itself and under its own addresses only, and a
  recording from its alias (`--from-alias`) and the live test of the sender take the first
  address that the send-as list holds as `accepted` and not as the primary, read at runtime
  and printed nowhere. Where the list holds none, the recording is refused and the live test
  fails. It also says how the recorder writes a send-as list into a fixture, which From the
  composer writes and what a call with `send_as_email` reads.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/150)

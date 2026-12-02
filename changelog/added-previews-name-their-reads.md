- Each write tool's preview carries `reads`, the operations that it read:
  `["gmail.users.messages.get"]` for a reply's preview, which reads the original's headers, and
  `[]` for every other, which sends nothing. (sdk-core ADR-0050,
  https://github.com/xippios/sdk-google-mail/issues/74)

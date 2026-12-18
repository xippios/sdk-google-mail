- The previews of `create_draft`, `update_draft` and `send_message` carry `warnings`, one
  sentence for each thing the confirmed call would lose, `[]` where it loses nothing: each
  file, the HTML part and, by their count, the Cc and Bcc recipients of the draft that an
  update does not give again, a kept conversation under another subject, and a subject that
  stays empty. (https://github.com/xippios/sdk-google-mail/issues/119,
  https://github.com/xippios/sdk-google-mail/issues/131)

- The previews of `create_draft`, `update_draft` and `send_message` carry `warnings`, one
  sentence for each thing the confirmed call would lose, `[]` where it loses nothing: each
  file and the HTML part of the draft that an update does not give again, by their count the
  Cc and Bcc recipients of the draft that it gives in none of `to`, `cc` and `bcc`, a kept
  conversation under another subject, and a subject that stays empty. (https://github.com/xippios/sdk-google-mail/issues/119,
  https://github.com/xippios/sdk-google-mail/issues/131)

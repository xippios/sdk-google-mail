- The preview of `delete_draft` reads the draft, one `drafts.get` of 60 quota units, and shows
  its To, Cc, Bcc and Subject in `headers`, with `gmail.users.drafts.get` in `reads`. An id
  that names no draft is refused there by Gmail's answer, where the preview answered without
  a request. (https://github.com/xippios/sdk-google-mail/issues/39)

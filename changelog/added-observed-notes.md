- What Gmail and Google's token endpoint do that no page of their documentation states stands
  in `docs/upstream/OBSERVED.md`, each note with its operation, its date and its recording: the
  HTTP 403 of a call that the grant does not cover, the answers without a quota header, the
  lifetime of the refresh token in a refresh's answer, and the headers that Gmail adds to a sent
  message. The code's comments cited a document outside the repository for them.
  (https://github.com/xippios/sdk-google-mail/issues/35)

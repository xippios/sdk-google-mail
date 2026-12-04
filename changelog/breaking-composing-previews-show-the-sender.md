- The previews of `create_draft`, `update_draft` and `send_message` read the account's
  address as `get_profile` does, one `users.getProfile` of 1 quota unit, and show it as
  `from_`, the From that Gmail sets, with `gmail.users.getProfile` in `reads`. A new message's
  preview sent no request before, so it now needs a valid grant, as the confirmed call does.
  (https://github.com/xippios/sdk-google-mail/issues/39)

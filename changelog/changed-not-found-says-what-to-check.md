- A 404 of Gmail, and a 403 of a reason that the package does not word itself, keep Gmail's
  `reason` and `message` whole, where 0.4.0 cut the answer's JSON at 200 characters. A 404 on
  an id says that no such message, thread, draft, attachment or label stands in the account
  and what to check, such as another account's id, a draft's id in place of its message's or a
  label's name in place of its id, and a draft's deletion sent twice says so. Gmail's 400 on
  an attachment's id or on an `Invalid label` of `messages.list` says how the attachment or the
  label is named, and the classes stay `NotFoundError`, `AuthError` and `InvalidRequestError`.
  (https://github.com/xippios/sdk-google-mail/issues/126)

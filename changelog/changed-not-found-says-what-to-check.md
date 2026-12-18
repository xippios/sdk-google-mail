- A 404 of Gmail, and a 403 of a reason that the package does not word itself, keep Gmail's
  `reason` and `message` whole, where 0.4.0 cut the answer's JSON at 200 characters. A 404 on
  an id says that no such message, thread, draft, attachment or label stands in the account
  and what to check: another account's id, a draft's id in place of its message's, a label's
  name in place of its id; a draft's deletion sent twice says so. The classes stay
  `NotFoundError` and `AuthError`. (https://github.com/xippios/sdk-google-mail/issues/126)

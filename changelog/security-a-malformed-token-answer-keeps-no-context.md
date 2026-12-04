- The `ValidationError` of a token answer that is not the documented one keeps no part of the
  answer behind it: pydantic's own error, which quotes the access token, is neither its cause
  nor its context, where it stood as the context that a debugger or an error tracker reads.
  (https://github.com/xippios/sdk-google-mail/issues/61)

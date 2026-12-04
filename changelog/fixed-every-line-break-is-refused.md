- A subject that holds a vertical tab, a form feed, U+001C to U+001E, U+0085, U+2028 or U+2029,
  and an address whose display name holds U+0085, U+2028 or U+2029, are refused before any
  request as a line break, where the composer raised a bare `ValueError`. An address that holds
  a vertical tab, a form feed or U+001C to U+001E was refused already, and its refusal now names
  the line break. (https://github.com/xippios/sdk-google-mail/pull/104)

- A recipient whose domain is not ASCII is sent in the domain's IDNA form,
  `xn--bcher-kva.example` for `bücher.example`, where it was refused before any request. A
  domain that is no valid internationalized domain name is still refused there.
  (https://github.com/xippios/sdk-google-mail/issues/7)

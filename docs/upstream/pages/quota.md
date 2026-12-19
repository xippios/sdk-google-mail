Converted by `scripts/refresh_upstream.py` from https://developers.google.com/workspace/gmail/api/guides/quotas; see `../FETCHED.md`.

# Gmail API and MCP server quotas

> As of May 1, 2026, the Gmail API, Google Calendar API, and Google Drive API have
> updated usage quotas. All eight generally available Google Workspace MCP
> servers follow Standard Tier and Scaled Tier quota rules, including a Standard
> Tier limit of 5,000 requests per day, per project, per product. Standard Tier
> limits and Scaled Tier billing take effect across all projects on April 1, 2027.
> Per-request billing applies initially to the Gmail API,
> Calendar API, and Drive API and their MCP servers. For
> rollout timelines and policy details, see
> [Usage tiers and quotas for
> Google Workspace APIs and MCP servers](https://developers.google.com/workspace/guides/quota-usage-tiers).

As the Gmail API is a shared service, we apply quotas to make sure it's used
fairly by all users and to protect the overall performance of the
Google Workspace system.

Use this document to understand Gmail API and MCP server usage and
quotas. For pricing, see [Understand Google Workspace API and MCP server pricing
and billing tiers](https://developers.google.com/workspace/guides/quota-pricing).

## Monitor your usage

There are two ways to monitor your Gmail API and MCP server usage and
quota information:

1. To monitor your usage from the Quotas & System Limits tab of an API or MCP
   service page:

   - **Gmail API**: In the Google Cloud console, click **Menu**
     \> **APIs & Services**
     \> **Enabled APIs & Services**
     \> **Gmail API**
     \> **Quotas & System Limits**.

     [Go to Gmail API Quotas & System Limits](https://console.cloud.google.com/apis/api/gmail.googleapis.com/quotas)
   - **Gmail MCP server**: In the Google Cloud console, click
     **Menu**
     \> **APIs & Services**
     \> **Enabled APIs & Services**
     \>
     **Gmail MCP API**
     \> **Quotas & System Limits**.

     [Go to Gmail MCP API Quotas & System Limits](https://console.cloud.google.com/apis/api/gmailmcp.googleapis.com/quotas)
2. To monitor your usage from the Google Workspace dashboard:

   1. In the Google Cloud console, click **Menu**
      \> the **View all products** tile
      \> **Google Workspace**
      \> **Dashboard**.

      [Go to Google Workspace dashboard](https://console.cloud.google.com/workspace-api/dashboard)
   2. If prompted to select a Google Cloud project, select the one that you want
      to monitor.
   3. Optionally, in the upper-right corner of the Dashboard tab, you can set
      the time range (1 day, 7 days, or 30 days). This lets you gauge your
      usage over different periods.
   > **Note:** The Google Workspace dashboard doesn't display the
   > Gmail MCP server's Standard Tier limit of 5,000 requests per
   > day, per project. To monitor that limit, view the **Quotas & System Limits**
   > tab on the **Gmail MCP API** page.

## Usage tiers

Google Workspace APIs are accessible under two tiers:

- **Standard Tier**: Enabled by default at no cost for all new and
  existing Cloud projects, with published usage limits. Starting
  November 24, 2026, projects with higher limits keep running, but they can't
  request additional quota without enrolling in the Scaled Tier (or
  attesting to the internal-use exception). Starting April 1, 2027,
  unenrolled projects revert to Standard Tier limits, and excess requests
  are throttled. Usage on this tier never produces charges on a Google Cloud
  bill.
  - **Standard Tier with internal-use exception**: Designate eligible
    internal projects as "Internal-use exception" and request higher
    per-project REST API and MCP server usage quotas without switching to
    the Scaled Tier. Internal agentic use cases aren't required to use MCP
    and can choose to use REST APIs, MCP servers, or the
    [Google Workspace command-line
    interface](https://developers.google.com/workspace/guides/workspace-cli), `gwscli`.
- **Scaled Tier**: Designed for applications and AI agents that need higher
  rate quotas. Starting April 1, 2027, Gmail API charges apply
  after daily usage exceeds the bucket's [daily no-charge
  allowance](https://developers.google.com/workspace/gmail/api/guides/quotas#daily-threshold) for the linked Google Cloud Billing
  account. On the same date, Scaled Tier Gmail MCP server usage
  begins incurring charges from the first request (with no daily no-charge
  allowance). Prices are quoted across three [billing tier
  buckets](https://developers.google.com/workspace/guides/quota-pricing#billing-buckets) (Light, Medium,
  and Premium).

> **Note:** MCP requirement enforcement starts February 1, 2027. External AI agents or
> similar access tools calling Google Workspace data must use
> Google Workspace MCP servers or `gwscli`. Internal agentic use cases
> aren't required to use MCP and can choose to use REST APIs, MCP servers, or
> `gwscli`.

To learn more about tier policies, quotas, and pricing, see [Usage tiers and
quotas for Google Workspace APIs and MCP
servers](https://developers.google.com/workspace/guides/quota-usage-tiers).

## Daily no-charge allowances

Projects on the Standard Tier never incur Google Cloud charges (GA MCP
servers are capped at 5,000 no-cost requests per day, per project). For
Cloud projects enrolled in the Scaled Tier, the following billing rules
apply:

- **Gmail API**: Your linked Google Cloud Billing account
  receives daily no-charge allowances of HTTP `2xx` (`200`–`299`)
  requests—including `200 OK` and `204 No Content` responses—for each
  [billing tier bucket](https://developers.google.com/workspace/guides/quota-pricing#daily-allowances)
  (70,000,000 Light, 10,000,000 Medium, and 1,000,000 Premium requests per
  day across all projects sharing the billing account), resetting at midnight
  Pacific Time (PT). Both Google Cloud Billing and the
  Google Cloud console count only HTTP `2xx` responses, excluding `3xx`,
  `4xx`, and `5xx` responses.
- **Gmail MCP server**: Scaled Tier MCP usage has no daily
  no-charge allowance (0 billing units per day), so charges apply from the
  first successful HTTP `2xx` request starting April 1, 2027. Failed
  `tools/call` requests that return HTTP `200` with `isError: true` in the
  JSON-RPC response don't count toward Scaled Tier billing. This exclusion
  covers tool execution and argument-translation errors such as invalid
  arguments, missing resources, permission denials, and declined user
  confirmations. HTTP `3xx`, `4xx`, and `5xx` responses also don't count
  toward billing.

  By default, each tool call counts as 1 billing unit and 1 request toward
  the Standard Tier daily limit. Some composite tools count as multiple
  billing units and daily requests per call because they make multiple API
  calls. For per-tool daily request costs, see [Gmail MCP
  toolset quotas](https://developers.google.com/workspace/gmail/api/guides/quotas#gmail-mcp-toolsets).

Non-billed responses, such as `304 Not Modified` and `4xx` or `5xx` error
responses, still count toward 1-minute rate-limit quotas. Failed MCP
`tools/call` requests also count toward 1-minute rate-limit quotas and the
Standard Tier daily MCP limit of 5,000 requests per day, per project.

## Gmail API quotas

Quotas are defined in terms of [quota units](https://developers.google.com/workspace/gmail/api/guides/quotas#per-method-quota), an abstract
unit of measurement representing Gmail resource usage.

The Gmail API enforces two types of quotas:

- **Per minute per project:** The maximum number of quota units your
  Cloud project can use in one minute.
- **Per minute per user per project:** The maximum number of quota units that
  any single user can make within your Cloud project in one minute.
  This quota helps ensure a fair distribution of capacity among your app's
  users.

The following table details these usage limits:

| Usage limit type | Limit |
| --- | --- |
| Per minute per project | 1,200,000 quota units |
| Per minute per user per project | 6,000 quota units |

If you exceed a quota, you'll receive a [`403: User rate limit
exceeded`](https://developers.google.com/workspace/gmail/api/guides/handle-errors#user-rate-limit) HTTP
status code response. If this happens, you should use an [exponential backoff
algorithm](https://developers.google.com/workspace/gmail/api/guides/quotas#exponential-backoff) and try again later.

For additional information on handling limit errors, see [Resolve
errors](https://developers.google.com/workspace/gmail/api/guides/handle-errors).

### Per-method quota unit costs

The number of quota units consumed per request varies depending on the method
you call and the query parameters.

A [billing tier bucket](https://developers.google.com/workspace/guides/quota-pricing#billing-buckets) is a
pricing category (Light, Medium, or Premium) that groups API methods and
MCP operations based on their resource intensity, operational complexity, and
payload size. Under the Scaled Tier, REST API operations within a bucket only
begin counting as billable requests after daily traffic exceeds that specific
bucket's independent daily no-charge allowance.

The [`drafts.get`](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/get),
[`messages.get`](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get),
and [`threads.get`](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.threads/get)
methods use dynamic quota costs based on the
[`format`](https://developers.google.com/workspace/gmail/api/reference/rest/v1/Format) query parameter.
Retrieving full message content (such as the default `full` format or `raw`)
consumes three times as many quota units as using `metadata` or `minimal`,
which omit message bodies. To reduce quota usage when you don't need full
message payloads, set `format` to `metadata` or `minimal`.

The following table outlines the per-method quota unit usage and associated
billing tier bucket:

| Method | Quota units | Billing tier bucket |
| --- | --- | --- |
| `drafts.create` | 10 | Medium |
| `drafts.delete` | 10 | Medium |
| `drafts.get` | 20, or 60 when `format` is `full`, `raw`, or `html` | Light |
| `drafts.list` | 5 | Light |
| `drafts.send` | 100 | Medium |
| `drafts.update` | 15 | Medium |
| `getProfile` | 1 | Light |
| `history.list` | 2 | Light |
| `labels.create` | 5 | Medium |
| `labels.delete` | 5 | Medium |
| `labels.get` | 1 | Light |
| `labels.list` | 1 | Light |
| `labels.update` | 5 | Medium |
| `messages.attachments.get` | 20 | Medium |
| `messages.batchDelete` | 50 | Premium |
| `messages.batchModify` | 50 | Premium |
| `messages.delete` | 10 | Medium |
| `messages.get` | 20, or 60 when `format` is `full`, `raw`, or `html` | Medium |
| `messages.import` | 25 | Medium |
| `messages.insert` | 25 | Medium |
| `messages.list` | 5 | Light |
| `messages.modify` | 5 | Medium |
| `messages.send` | 100 | Medium |
| `messages.trash` | 20 | Medium |
| `messages.untrash` | 5 | Medium |
| `settings.delegates.create` | 100 | Premium |
| `settings.delegates.delete` | 5 | Medium |
| `settings.delegates.get` | 1 | Light |
| `settings.delegates.list` | 1 | Light |
| `settings.filters.create` | 5 | Medium |
| `settings.filters.delete` | 5 | Medium |
| `settings.filters.get` | 1 | Light |
| `settings.filters.list` | 1 | Light |
| `settings.forwardingAddresses.create` | 100 | Premium |
| `settings.forwardingAddresses.delete` | 5 | Medium |
| `settings.forwardingAddresses.get` | 1 | Light |
| `settings.forwardingAddresses.list` | 1 | Light |
| `settings.getAutoForwarding` | 1 | Light |
| `settings.getImap` | 1 | Light |
| `settings.getPop` | 1 | Light |
| `settings.getVacation` | 1 | Light |
| `settings.sendAs.create` | 100 | Premium |
| `settings.sendAs.delete` | 5 | Medium |
| `settings.sendAs.get` | 1 | Light |
| `settings.sendAs.list` | 1 | Light |
| `settings.sendAs.update` | 100 | Premium |
| `settings.sendAs.verify` | 100 | Premium |
| `settings.updateAutoForwarding` | 5 | Medium |
| `settings.updateImap` | 5 | Medium |
| `settings.updatePop` | 100 | Medium |
| `settings.updateVacation` | 5 | Medium |
| `stop` | 50 | Light |
| `threads.delete` | 20 | Premium |
| `threads.get` | 40, or 120 when `format` is `full` | Premium |
| `threads.list` | 10 | Light |
| `threads.modify` | 10 | Premium |
| `threads.trash` | 20 | Premium |
| `threads.untrash` | 10 | Premium |
| `watch` | 100 | Premium |

### Sending limits

The Gmail API enforces the following sending limits:

- When using the Gmail API, there's a limit of 500 recipients per
  email message.
- For more information, see [Limits for sending and receiving
  emails](https://support.google.com/mail/answer/22839) and
  [Gmail sending limits in Google Workspace](https://knowledge.workspace.google.com/admin/gmail/gmail-sending-limits-in-google-workspace).

## Gmail MCP server quotas

The Gmail MCP server uses a query cost allocation metric for
per-minute quotas and a request count metric for daily quotas. The following
tables detail these quotas and the query cost for each Gmail
MCP server tool.

The Gmail MCP server enforces three types of quotas:

- **Per minute per project:** The maximum query cost your
  Cloud project can use in one minute.
- **Per minute per user per project:** The maximum query cost that any single
  user can use within your Cloud project in one minute.
- **Per day per project (Standard Tier):** The maximum number of requests
  your Cloud project can make in one day on the Standard Tier,
  resetting at midnight Pacific Time (PT). Requesting a higher limit requires
  turning on the internal-use exception for eligible internal projects or
  enrolling in the [Scaled Tier](https://developers.google.com/workspace/gmail/api/guides/quotas#usage-tiers). Some composite tools count as
  multiple requests per call toward this daily limit. For per-tool costs, see
  [Gmail MCP toolset quotas](https://developers.google.com/workspace/gmail/api/guides/quotas#gmail-mcp-toolsets).

The following table details these quotas:

| Usage limit type | Limit |
| --- | --- |
| Per minute per project | 1,200,000 query cost units |
| Per minute per user per project | 15,000 query cost units |
| Per day per project on the Standard Tier | 5,000 requests |

### Gmail MCP toolset quotas

The following table details the query cost, daily request cost in billing
units, and [billing tier
bucket](https://developers.google.com/workspace/guides/quota-pricing#billing-buckets) for each generally
available `gmailmcp.googleapis.com` tool on `/mcp/v1` and `/mcp/v1self`.
Composite tools that make multiple underlying API calls count as multiple
requests toward the Standard Tier daily limit and multiple billing units toward
Scaled Tier billing, as listed in the table.

Calls to the [`/mcp/v1self`](https://developers.google.com/workspace/guides/mcp-elicitation#endpoints)
fallback endpoint share the same per-tool query costs, daily request costs,
billing tier buckets, and project-level Standard Tier and Scaled Tier limits as
`/mcp/v1`. Combined usage across `/mcp/v1` and `/mcp/v1self` counts toward the
same per-project and per-user quotas. The `/mcp/v1self` endpoint exposes a
subset of these tools and omits tools that always require interactive approval.

> **Note:** These static query costs are subject to change as Gmail MCP
> tools transition to dynamic quota charging based on item count and message
> format.

<table>
<tr><th>Endpoint</th><th>Tool</th><th>Query cost</th><th>Daily request cost (billing units)</th><th>Billing tier bucket</th></tr>
<tr><td rowspan="30"><p>/mcp/v1</p></td><td><p><code>apply_sensitive_message_label</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>apply_sensitive_thread_label</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>create_draft</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>create_filter</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>create_label</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>forward</code></p></td><td><p>160</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>get_draft</code></p></td><td><p>45</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>get_message</code></p></td><td><p>60</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>get_thread</code></p></td><td><p>110</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>label_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>label_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>list_drafts</code></p></td><td><p>600</p></td><td><p>10</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>list_filters</code></p></td><td><p>1</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>list_labels</code></p></td><td><p>1</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>mark_message_spam</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>mark_thread_spam</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>reply</code></p></td><td><p>160</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>search_threads</code></p></td><td><p>700</p></td><td><p>10</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>send_message</code></p></td><td><p>100</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>trash_message</code></p></td><td><p>20</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>trash_thread</code></p></td><td><p>20</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>unlabel_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>unlabel_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>unmark_message_spam</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>unmark_thread_spam</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>untrash_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>untrash_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>update_draft</code></p></td><td><p>15</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>update_label</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>update_message_labels</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td rowspan="25"><p>/mcp/v1self</p></td><td><p><code>create_draft</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>create_filter</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>create_label</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>get_draft</code></p></td><td><p>45</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>get_message</code></p></td><td><p>60</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>get_thread</code></p></td><td><p>110</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>label_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>label_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>list_drafts</code></p></td><td><p>600</p></td><td><p>10</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>list_filters</code></p></td><td><p>1</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>list_labels</code></p></td><td><p>1</p></td><td><p>1</p></td><td><p>Light</p></td></tr>
<tr><td><p><code>mark_message_spam</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>mark_thread_spam</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>search_threads</code></p></td><td><p>700</p></td><td><p>10</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>trash_message</code></p></td><td><p>20</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>trash_thread</code></p></td><td><p>20</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>unlabel_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>unlabel_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>unmark_message_spam</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>unmark_thread_spam</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>untrash_message</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>untrash_thread</code></p></td><td><p>10</p></td><td><p>1</p></td><td><p>Premium</p></td></tr>
<tr><td><p><code>update_draft</code></p></td><td><p>15</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>update_label</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
<tr><td><p><code>update_message_labels</code></p></td><td><p>5</p></td><td><p>1</p></td><td><p>Medium</p></td></tr>
</table>

For more information, see the [Gmail MCP
Reference](https://developers.google.com/workspace/gmail/api/reference/mcp).

## Troubleshoot issues

If you encounter issues with API and MCP server quotas, use the following
troubleshooting options.

### Resolve time-based quota errors

For all time-based errors (maximum of N requests per X minutes), we recommend
your code catches the exception and uses a *truncated exponential backoff* to
make sure your devices don't generate excessive load.

Exponential backoff is a standard error handling strategy for network
applications. An exponential backoff algorithm retries requests using
exponentially increasing wait times between requests, up to a maximum backoff
time. If requests are still unsuccessful, it's important that the delays between
requests increase over time until the request is successful.

#### Example algorithm

An exponential backoff algorithm retries requests exponentially, increasing the
wait time between retries up to a maximum backoff time. For example:

1. Make a request to the Gmail API.
2. If the request fails, wait 1 second + `random_number_milliseconds` and retry the
   request.
3. If the request fails, wait 2 seconds + `random_number_milliseconds` and retry the
   request.
4. If the request fails, wait 4 seconds + `random_number_milliseconds` and retry the
   request.
5. Do so up to a `maximum_backoff` time.
6. Continue waiting and retrying up to some maximum number of retries, but
   don't increase the wait period between retries.

where:

- The wait time is `min(((2^n)+random_number_milliseconds), maximum_backoff)`,
  with `n` incremented by 1 for each iteration (request).
- `random_number_milliseconds` is a random number of milliseconds less than or
  equal to 1,000. This helps to avoid cases in which many clients are
  synchronized by some situation and all retry at once, sending requests in
  synchronized waves. The value of `random_number_milliseconds` is
  recalculated after each retry request.
- `maximum_backoff` is typically 32 or 64 seconds. The appropriate value
  depends on the use case.

The client can continue retrying after it has reached the `maximum_backoff`
time. Retries after this point don't need to continue increasing backoff time.
For example, if a client uses a `maximum_backoff` time of 64 seconds, then after
reaching this value, the client can retry every 64 seconds. At some point,
clients should be prevented from retrying indefinitely.

The wait time between retries and the number of retries depend on your use case
and network conditions.

### Resolve MCP server quota errors

When you exceed a per-minute MCP server quota, the server returns an HTTP
`429 Too Many Requests` error. Use
[truncated exponential backoff](https://developers.google.com/workspace/gmail/api/guides/quotas#exponential-backoff) to retry HTTP
`429` per-minute rate-limit errors. If you reach the Standard Tier
daily limit of 5,000 requests per day, per project, wait until the quota resets
at midnight Pacific Time, turn on the
[internal-use
exception](https://developers.google.com/workspace/guides/quota-dashboard#turn-on-internal) for eligible internal projects, or enroll in the
[Scaled Tier](https://developers.google.com/workspace/guides/quota-dashboard#turn-on-scaled) and
request a quota increase.

Don't run automatic exponential backoff retries on non-rate-limit
`tools/call` failures that return HTTP `200` with
`isError: true`, such as invalid arguments, missing resources,
permission denials, or declined user confirmations. Although these failed tool
calls don't count toward Scaled Tier billing, retrying them still consumes your
1-minute rate-limit quotas and the Standard Tier daily limit.

For MCP authentication and connection troubleshooting, see the
Troubleshooting section in
[Configure the
Google Workspace MCP servers](https://developers.google.com/workspace/guides/configure-mcp-servers#troubleshooting).

## Related topics

- [Batch requests](https://developers.google.com/workspace/gmail/api/guides/batch)
- [Performance tips](https://developers.google.com/workspace/gmail/api/guides/performance)
- [View and manage quotas](https://docs.cloud.google.com/docs/quotas/view-manage)

Except as otherwise noted, the content of this page is licensed under the [Creative Commons Attribution 4.0 License](https://creativecommons.org/licenses/by/4.0/), and code samples are licensed under the [Apache 2.0 License](https://www.apache.org/licenses/LICENSE-2.0). For details, see the [Google Developers Site Policies](https://developers.google.com/site-policies). Java is a registered trademark of Oracle and/or its affiliates.

Last updated 2026-12-12 UTC.

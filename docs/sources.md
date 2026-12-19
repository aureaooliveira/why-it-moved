# Sources

Research date: 2026-12-19. Owner: Aurea Oliveira.

This file lists every news and announcement source the collector may fetch, and the sources that were considered and left out. The collector only ever fetches sources in **Allowed sources**. `src/whyitmoved/sources/registry.toml` is transcribed from that table, and a test keeps the two in sync.

For each source, the research checked three things: that the feed exists and gives publish times with a time zone, that robots.txt does not disallow the feed path, and what the site's terms say about automated access, reuse and AI.

This is a good-faith reading of public terms, not legal advice. Re-check a source's terms before relying on it beyond this portfolio project.

## What the collector stores

For every source: only the item title, a short plain-text summary from the feed, the link and the publish time. It never fetches or stores full articles. The dashboard always links back to the original page and names the source.

## Allowed sources

| id | name | kind | format | url | terms_url | min poll (minutes) | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| coinbase-exchange-status | Coinbase Exchange Status | official | rss | https://status.exchange.coinbase.com/history.rss | https://www.coinbase.com/legal/user_agreement/united_states | 10 | Status page of the exchange we stream from: maintenance, market openings, trading suspensions, limit-only mode, network delays. Feed published for subscription; robots.txt only disallows `/api/` and `/embed/`. Times include an offset (for example `-0800`). |
| coinbase-status | Coinbase Status | official | rss | https://status.coinbase.com/history.rss | https://www.coinbase.com/legal/user_agreement/united_states | 10 | Status page of Coinbase retail services: incidents, maintenance, delayed sends and receives per network. Same robots.txt rules as above. Times include an offset. |
| sec-press-releases | U.S. SEC press releases | official | rss | https://www.sec.gov/news/pressreleases.rss | https://www.sec.gov/about/privacy-information | 30 | Public information that may be copied and redistributed, citing the SEC. The SEC limits clients to 10 requests per second and does not allow unclassified bots, so send a descriptive User-Agent with a contact address. robots.txt does not disallow `/news/`. Usually market-wide. |
| cftc-press-releases | U.S. CFTC press releases | official | rss | https://www.cftc.gov/RSS/RSSGP/rssgp.xml | https://www.cftc.gov/SitePolicies/index.htm | 30 | U.S. federal government work, not subject to copyright (17 U.S.C. § 105). Times include an offset (`+0000`). The site policy page could not be opened during research. Usually market-wide. |
| fed-press-releases | Federal Reserve Board press releases | official | rss | https://www.federalreserve.gov/feeds/press_all.xml | https://www.federalreserve.gov/disclaimer.htm | 30 | Public domain; may be copied and distributed citing the Board. URL taken from the Board's official feeds page (https://www.federalreserve.gov/feeds/feeds.htm). The feed itself could not be opened during research, so check its date format on the first run. Usually market-wide. |

### Rules for every allowed source

- Poll no more often than the minimum interval above.
- Send `SourceSettings.user_agent`, which must name the project and give a contact address.
- Use conditional requests (ETag and Last-Modified) so unchanged feeds cost the server almost nothing.
- Cite the source by name and link to the original item.

## Not allowed

These sources were considered and left out. Do not add them to the registry without written permission from the publisher.

| name | feed | reason |
| --- | --- | --- |
| CoinDesk | https://www.coindesk.com/arc/outboundfeeds/rss/ | Terms forbid any robot, spider, scraper or other automated means without express written permission, and limit content to personal, non-commercial use. robots.txt blocks AI crawlers. The feed could not be opened during research. |
| Cointelegraph | https://cointelegraph.com/rss | Terms prohibit automated scraping and independent content pipelines without written authorization, and prohibit using content to operate AI systems without consent. |
| Decrypt | https://decrypt.co/feed | Terms forbid robots, spiders or scripts that scrape the content without written consent, and limit use to noncommercial purposes. |
| The Block | https://www.theblock.co/rss.xml | Terms allow its RSS feed only in an RSS feed reader, forbid systematic or automated collection, and forbid processing content with AI to summarise or paraphrase it. |

## Follow-ups

- **Crypto news coverage.** None of the crypto news outlets checked allows automated collection, so v1 attributes moves to official sources only. Options for later: ask CoinDesk, Decrypt or another outlet for written permission, or use a news API whose terms allow this use.
- **Coinbase listing announcements.** New asset listings are announced on Coinbase's blog and social accounts, with no feed found. Market openings do appear in the Coinbase Exchange Status feed, which is allowed above.
- **Other exchanges' status pages.** Add when a second exchange is supported.

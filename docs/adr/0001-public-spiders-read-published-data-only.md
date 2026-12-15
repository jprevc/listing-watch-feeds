# Public Spiders read published data only

Listing Watch's Spiders were all in the private `listing-watch-spiders` repo, because scraping specific sites may break their terms of service (see that repo's ADR 0001). Some Spiders don't scrape anything: they read data a site publishes so that programs can read it, such as an RSS or Atom feed, or the public posting API that an applicant-tracking system (Ashby, Greenhouse, Lever) offers so companies can show their open jobs anywhere. Those carry none of the scraping risk, so they live here, in a public repo, as their own Plugin.

A Spider belongs here only if every request it makes goes to a feed or an API the site documents or offers for this use. A Spider that parses a site's HTML pages, imitates a browser, or works around a block belongs in the private repo, even when it reads the same site.

## Consequences

- Test fixtures are synthetic. A feed or API response copied from a real site is third-party content and isn't committed here.
- Requests identify the Plugin honestly; no browser User-Agent.
- Moving a Spider here from the private repo keeps its entry-point name, because Queries store it, and the private repo drops it in the same deploy: the Core refuses to start when two Plugins register the same Spider name.

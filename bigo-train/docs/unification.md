# Creator network integration — 2026-12-27

Goal: join the supplied visual city/design system, Redis creator train, and SQLite
account implementation into one usable creator discovery and sharing product.

Acceptance: creators from supported platforms can sign up, publish/edit/unpublish
an account-owned profile, appear in a paginated searchable directory, and share a
canonical profile. External URLs are HTTPS and platform restricted; they do not
claim ownership or API integration. Train writes still require Bigo ownership.

Execution: add SQLite profile/link storage and HTTP boundary tests; add shared
public navigation and responsive discovery/profile/editor pages; connect account
onboarding and retain the city; fix referral continuity, train promises, and
search metadata/sitemap; verify with pytest, real Redis/SQLite HTTP and browser
execution, then independently review the diff.

Measure campaign arrivals, successful signups, publishing and outbound profile
clicks with daily aggregate counters. No IP, raw referrer, visitor identifier or
third-party tracker is stored. Counters measure requests, not unique people.
No external posts are sent automatically. Public platform links are not synced
feeds. Friends, messaging, uploads and groups remain future social phases.

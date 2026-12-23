# AIRx Elite Media HUB — B06 development milestone 1

Founders: Clarence & Julia Kingston. Tagline: Your Entertainment. Your Way.

B05 main remains the known working Android baseline. B06 is a separate package (com.airx.elite.b06); no upgrade/uninstall of B05 is required. The pinned Kodi engine and third-party add-on settings remain unchanged. The B06 home/title and Android label are updated. No AIO or Kingston Digital corporate branding.

The catalog foundation in b06/smartlibrary.py accepts explicitly approved provider listings, groups known movie/episode identities, preserves ambiguous titles separately, retains each provider reference, and searches the resulting titles. Its ranking function accepts local playback observations; no network checks or measured performance claims are fabricated. The tests exercise this logic with synthetic listings. It is not yet connected to the Kodi UI or runtime.

Next milestones: native Kodi JSON-RPC provider discovery; user-approved directory selection and bounded catalog refresh; local cache and category screens; playback observation and safe fallback; real Android runtime test. Add-ons can expose menus rather than full catalogs, and must be independently authorized. Fire OS ARM64 target follows Android; ARM32 devices need a different native build. No Vega OS compatibility is claimed. No extra fixed service costs planned.

Do not release until native runtime and license compliance are verified. See original README for engine licensing and upstream source.

## Milestone 2: native integration candidate
Bundled plugin uses internal xbmc.executeJSONRPC; no webserver or external app. The Smart Library home button opens it. Select trusted installed video add-ons, explicitly consent to running listing code, and select root items or one child folder per provider. Browse merged movie/episode/other titles and search locally, then choose an original add-on playback entry. Cache is private to this app profile and can be cleared. The integration intentionally does not crawl every directory, invent genre metadata, automatically resolve or benchmark streams, or automatically retry playback. Ranking is currently neutral until real observation capture is integrated. Some add-ons return direct URLs or nested folders only; those may not appear. All Video Add-ons remains available as the native fallback. Device testing is required.

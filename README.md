# AIRx B05 cloud build — development fork recipe

This public repository is a recipe for an independent, ARM64 Android test APK built from pinned Kodi 21.3 Omega source (a3a448d26b8d560a65655dab2cd122994dc4e146). It is not a finished APK or a claim of full add-on compatibility. The internal native library name remains Kodi for compatibility; the launcher label, package ID (`com.airx.firetv.b05`) and home screen are independent. No other Kodi application is needed if the APK successfully builds and runs. No separate player handoff. VLC, automatic cross-provider catalog aggregation, and binary PVR/inputstream build/testing are not included.

## AIRx navigation and catalog scope
The AIRx home screen's **Browse Everything** entry opens Kodi's native video add-on source hub, which gathers installed/enabled video add-ons from the repositories you have installed. It is a single place to enter those add-ons, but each add-on still presents its own catalog. A true cross-add-on title index and one search across arbitrary add-ons are not part of this first native build; they require provider-specific adapters and later device testing. **My Library** remains the combined Kodi library view for items actually added to the local library.

## Start the free cloud job
Create a new public repository from this directory, with all files including `.github/workflows/build-airx.yml`. Read the Android SDK terms before dispatching. In Actions choose AIRx B05 Native Android > Run workflow. Only public repositories are accepted by the workflow. The hosted standard Ubuntu x64 runner may run out of disk or exceed its job time limit; there is no paid fallback. No secret or signing key is uploaded. Each new run uses a disposable debug signing key; future builds may require uninstalling this test package (which deletes its local settings) before installing a different signature. Never uninstall earlier AIRx packages.

A successful run uploads an ARM64 APK, signature/package inspection output, SHA-256, source overlay patch, and two test add-on ZIPs. A separate diagnostic artifact contains build.log. Download and extract the APK artifact; save it in Desktop\\AIRX BUILD UPDATES. APK packaging verification is not native runtime verification.

## Device acceptance
1. Check your phone supports arm64-v8a. Install the B05 test APK only after successful cloud verification. Launch AIRx, not Kodi.
2. Copy the included runtime probe ZIP into the phone's Downloads folder. AIRx > My Add-ons > Install from zip file. AIRx sets Kodi's native `addons.unknownsources` setting ON by default so third-party add-on ZIPs can be installed without first finding that toggle. This is an in-app Kodi add-on setting, not Android's separate permission to install the AIRx APK. Only install ZIPs from sources you trust; unknown add-ons can execute code. Watch Sources > AIRx Runtime Probe > Play AIRx offline test pattern. Expect a short local video with tone, proving listing, resolution and native playback.
3. Install the included upstream tutorial example ZIP (GPL-3.0) the same way. Watch Sources > Example Kodi Video Plugin. Expect 3 categories and 9 entries. Actual remote playback remains subject to network availability and authorization. No commercial feeds are bundled.
4. Add a trusted source URL in Add Source, then install its repository ZIP and add-on in My Add-ons. Use only sources you have permission to access and code you trust. Not all repositories, binaries or external services are compatible.

## Sources / license
Upstream build guide: https://github.com/xbmc/xbmc/blob/21.3-Omega/docs/README.Android.md
Source: https://github.com/xbmc/xbmc/tree/a3a448d26b8d560a65655dab2cd122994dc4e146
Example: https://github.com/romanvm/plugin.video.example/tree/8c7ac5e1a77f2559c6bcfc36f941f1fbb89d4a80
Kodi engine: GPL-2.0-or-later, plus component licenses. Estuary: CC BY-SA 4.0 and GPL-2.0. Preserve upstream copyright and licenses; this recipe contains the overlay and records the source revision and binary-capable patch. Before distributing any APK publicly, ensure the complete corresponding source and all license obligations are satisfied, and audit branding, trademarks and distribution identity: https://kodi.wiki/view/Official:Rebranding_Guidelines and https://kodi.wiki/view/Official:Distribution_Policy. Public workflow artifacts may be accessible to signed-in users; this is an experimental source-build candidate, not a store release. No upstream endorsement implied.

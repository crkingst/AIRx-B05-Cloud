# AIRx B09.6 Fire TV compatibility test plan

Baseline: B09.5 commit 665c654d9650a3a716c9def087fe2b505d9e8ddf. Retain Kodi 21.3, package ID, existing guide and settings; remove Gaia preset and shortcut only. Do not automatically remove installed add-ons or erase data.

CI compiles separate ARMv7 and ARM64 APKs, runs regression and offline kit tests, verifies manifest, native libraries, embedded assets, CRC, signature and records certificate/hash. No single fat APK is implied. Android-based Fire OS only; non-Android platforms are out of scope. New branch may not have access to previous signing cache; compare actual signer SHA-256 before installing over any prior APK. Never uninstall the working copy to force installation.

Physical acceptance gate: on a spare Android-based Fire TV, verify installation, cold launch, home navigation, existing guide/favorites, source ZIP safety, and device diagnostics (model, firmware, kernel, OS ABIs, process bits, installed add-on metadata and declared dependencies). Repeat on Toshiba and Insignia only when safe; record failures. Add-on engine startup is not verified by manifest inspection and no automatic engine substitution or restart is implemented. CI success is not physical device test success.

# Airwindows Listening Box installation

Target: RootlessJamesDSP-ViPER4Android 2.5.1-94 on SM-S928U.

1. Verify the files with `SHA256SUMS`.
2. Force-stop the normal RJDSP variant so it cannot claim the same AudioEffect UUID:
   `adb shell am force-stop me.timschneeberger.rootlessjamesdsp`
3. Copy the numbered EEL files to a user-visible folder such as `Download/EELVault-Airwindows/`. Do not copy them directly into the app's Liveprog directory.
4. Open each RootlessViPER4Android LiveProg card, tap `Liveprog script`, then `Import` and select the matching EEL file:

- Slot 1: `01-ChannelX-Conservative.eel`
- Slot 2: `02-ToTape9-Conservative.eel`
- Slot 3: `03-Srsly3-Conservative.eel`
- Slot 4: `04-X2Buss-Conservative.eel`

5. Enable one slot at a time, confirm audio, then enable the next slot. If the app restarts or AudioRecord throws, disable slots 2 through 4 and use the documented single-slot fallback.

# Pi84 0.7.3 — Native app launch hotfix

- Repair the native Python worker's mount namespace on the Pi Zero W (226/NAMESPACE). Replace the inaccessible /run mount with a bounded read-only private tmpfs; preserve the other filesystem, network, device and privilege restrictions.
- Existing signed native packages and their settings remain compatible. No new signing key or App Store republish is required.
- Diagnostic on the owner's Pi demonstrated successful worker startup with the replacement. Full on-device sandbox denial and Bluetooth/media tests remain required.

Includes all changes in 0.7.2; see docs/V072.md.

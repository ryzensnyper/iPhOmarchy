# iPhone 8 Plus Global (D21): Qualcomm MDM9655 ("Mav17") Cellular Bring-Up

Kernel patch series enabling the Qualcomm MDM9655 ("Mav17", PCI ID `17cb:0302`) cellular baseband on the Global iPhone 8 Plus (`D21`, `iPhone10,2`, Apple T8015 / A11) over PCIe port 2 + MHI + `rmnet` — Open PR: [OrchardLinux/linux#758](https://github.com/OrchardLinux/linux/pull/758).

*(Note: GSM-only iPhone 8 Plus `D211` uses an Intel XMM7480 modem; Global `D21` uses Qualcomm MDM9655 / Mav17.)*

## Patch Series

1. **`0001-dt-bindings-net-wwan-qcom-mdm9x35-pci-Add-the-Apple-.patch`**
   - Documents `pci17cb,302` (Qualcomm MDM9655 / Apple "Mav17") in `Documentation/devicetree/bindings/net/wwan/qcom,mdm9x35-pci.yaml`.
2. **`0002-PCI-pwrctrl-apple-baseband-Add-Apple-Mav17-17cb-0302.patch`**
   - Adds `pci17cb,302` to `pci-pwrctrl-apple-baseband.c` using the on-demand power sequence (port 2 stays powered off at boot until `/sys/bus/pci/slots/2/power` is written `1`).
3. **`0003-bus-mhi-host-pci_generic-Add-the-Apple-Mav17-modem.patch`**
   - Adds `mhi_apple_mav17_info` (`17cb:0302`, `fw = "apple/mav17/sbl1.mbn"`, 32 MiB MHI DMA window matching `AppleBasebandPCIMAVControl`'s `dart_limits`, `mru_default = SZ_2K`, `no_m3 = true`, `MHIDeviceLegacyADPL` channel/event layout shared with Mav13/Mav16).
4. **`0004-arm64-dts-apple-t8015-d21-Add-Qualcomm-Mav17-baseban.patch`**
   - Adds `arch/arm64/boot/dts/apple/t8015-mav17.dtsi` and includes it from `t8015-d21.dts`: PCIe port 2 (`bus-range = <2 2>` behind `dart_apcie2`, `PERST#` AP GPIO 166, `CLKREQ#` AP GPIO 162), 32 MiB IOVA reservation (`0xbdfff000..0xbfffefff`), and `/baseband` GPIOs decoded from D21's iOS 16.7.16 ADT (`bb-on` SMC GPIO 19 / `gP13`, `radio-on` AP GPIO 39, `reset` AP GPIO 210, `reset-detect` AP GPIO 101 active-high, `coredump` AP GPIO 209). Wi-Fi remains untouched on bus 1.
5. **`0005-PCI-Disable-ASPM-L0s-L1-L1SS-and-Clock-PM-on-Apple-M.patch`**
   - Disables PCIe ASPM L0s/L1/L1SS and Clock PM on `17cb:0302`. Leaving ASPM L1 active stalls downlink MHI MSIs on the `IP_HW0` channel until host MMIO wakes the link.

## Hardware Bring-Up Status (Verified Live on D21)

- **Power & PCIe enumeration:** `echo 1 > /sys/bus/pci/slots/2/power` powers on Mav17 (`reset_det alive`), applies the ASPM quirk automatically, boots `sbl1.mbn` over BHI, and exposes `/dev/wwan0sahara0`.
- **Sahara 12-image boot (6.77 s):** Streams all 12 personalized images + `bbticket.der` read-only from the phone's own iOS APFS volumes (`Preboot` `Baseband/Mav17/`, `Baseband Data` `/bbfs/efs1.bin`, and `Hardware` factorydata `bbpv`, `bbcl`, and Mav17-specific `bbpc` = image ID `0x50414300` `'PAC\0'`, using 32 KiB Sahara write chunks to match `mhi_wwan_ctrl`'s TX MTU). Enters MHI Mission Mode cleanly (`/dev/wwan0qmi0`, `/dev/wwan0at0`, `/dev/wwan0qcdm0`, `mhi_hwip0`).
- **RF & 4G LTE attach:** Both RF calibration flags report active (`0xE009=1`, `0xE018=1`). Attaches to 4G LTE in ~2 s once `efs1.bin` has seen the SIM under iOS (`CS: attached`, `PS: attached`).
- **Data plane (`rmnet0`):** With `qmi-proxy --no-exit` (avoiding MHI channel 14/15 STOP/START wedges), IPv6 disabled on `mhi_hwip0` and `rmnet0`, and `RMNET_FLAGS_INGRESS_DEAGGREGATION | RMNET_FLAGS_EGRESS_APPLE_TRAILER` (`flags = mask = 65`), `ping 1.1.1.1` gets **28–44 ms RTT (0% loss)** and HTTPS downloads reach **HTTP 200 (1.03 MiB, 766 packets, 0 errors)**.
- **Remaining userspace step (baseband activation):** Apple `BSP 0xB00C` reports `state = 1` (unactivated) on cold boot until the phone's own iOS activation ticket is supplied via `BSP 0xB00D` (`/var/lib/cellular/activation-ticket.der`). Without activation, active data calls are torn down after ~4–5 s (`3GPP Cause #36`) and subsequent `WDS Start Network` calls return Apple-proprietary `QMI error 518` (`0x0206`) until power-cycled — matching the Mav13/Mav16 requirement noted in `OrchardLinux/linux#250` and `#651`.

> **No Apple firmware, calibration blobs, EFS snapshots, activation tickets, or device identifiers are committed here.** All personalized files stay strictly local on the device (`0700`/`0600`, root-only).

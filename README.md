# AB1562E De-pumping

OpenAI Codex helped analyze and verify the v8 EQ curve and document its settings.

## Quick context for AI assistants

This repository documents a firmware-specific EQ adjustment for Airoha AB1562E earbuds. The goal is to reduce audible pumping by leaving headroom before the A2DP limiter. On the tested firmware, keep the limiter enabled because it also applies digital volume.

The [v8 EQ preset](backup/F262_v8_minus12.hex) is a 424-byte hex-encoded PEQ coefficient blob for 44.1 and 48 kHz. Its effective baseline gain is −12 dB. The ten band settings are listed below. The gain column gives individual filter gains, which combine to form the full response.

| Frequency | Filter | Gain | Q or slope |
|---|---|---:|---:|
| 30 Hz | Low shelf | 0 dB | — |
| 50 Hz | Low shelf | +10 dB | S = 1 |
| 130 Hz | Peaking | −2 dB | Q = 0.7 |
| 500 Hz | Peaking | +3 dB | Q = 1 |
| 700 Hz | Peaking | 0 dB | — |
| 1.3 kHz | Peaking | 0 dB | — |
| 3.2 kHz | Peaking | +1 dB | Q = 1 |
| 6 kHz | Peaking | −3 dB | Q = 2 |
| 9 kHz | Peaking | 0 dB | — |
| 16.7 kHz | Peaking | +3 dB | Q = 4 |

Use the [coefficient format](#peq-coefficient-format) to interpret the blob and the [tools section](#tools) to locate the decoder and preset utilities. Check the target firmware and back up its original preset keys before writing. Read the [hearing safety guidance](#hearing-safety-warning) before changing DSP settings.


Removing bass-induced "pumping" (the mids and highs ducking whenever the bass hits) on cheap TWS earbuds built on the **Airoha AB1562E**, by understanding the DSP signal chain and giving the EQ enough headroom, instead of fighting the limiter.

This repository is a write-up of the approach and the principles behind it, plus the small Python tools that were used. It is **not** a polished product. Read the [disclaimer](#disclaimer) first.

---

## TL;DR

- The A2DP chain is roughly: `decoder -> PEQ (with output gain) -> limiter + digital volume -> DAC -> fixed analog gain`.
- NVKey `0xE106` (A2DP audio "CPD") is a **single-band peak limiter** with its threshold at **-1.00 dBFS**.
- The factory EQ presets add **+4 dB of overall gain** plus up to **+8 dB at 40 Hz** and a **+5 dB shelf at 30 Hz**. Almost every kick drum pushes the signal over -1 dBFS, and the single-band limiter then pulls down the whole spectrum, so the mids and highs pump.
- **Do not disable the limiter.** On this firmware the per-level digital volume is applied inside that module: with `ENABLE=0` the pumping disappears, but volume control stops working too.
- **The fix:** keep the limiter on and lower the EQ preset's own output gain, so the frequencies where music actually carries energy stay below -1 dBFS. The limiter then almost never engages.

## The problem

With the factory presets, every bass hit made the rest of the mix "breathe". That's classic single-band compression or limiting: the gain reduction triggered by the low frequencies is applied to the whole signal.

## How the earbuds were reached

Airoha chips speak a vendor protocol called **RACE** (framing `05 5A <len LE16> <cmd LE16> <payload>`, response `05 5B`, notification `05 5D`). On this device it was reachable from macOS **without any authentication** over:

- **BLE GATT**: service `5052494D-2DAB-0341-6972-6F6861424C45`, TX `43484152-2DAB-3241-...`, RX `43484152-2DAB-3141-...` (via CoreBluetooth `retrieveConnectedPeripherals`, as the earbuds are already connected to the Mac).
- **Classic SPP/RFCOMM**: UUID `00000000-0000-0000-0099-AABBCCDDEEFF` (RFCOMM channel 3 on this unit). This also works while the earbuds are connected to a phone.

The protocol details were taken from the (non-obfuscated) Airoha SDK inside the vendor's Android tooling and cross-checked against public projects (see [references](#references)).

### RACE commands used

| Cmd | Meaning | Payload |
|---|---|---|
| `0x0A00` | Read NVKey | `<key LE16> <maxlen LE16>` |
| `0x0A01` | Write NVKey (full key) | `<key LE16> <data>` |
| `0x0A03` | NVKey reclaim (reserve space before writing) | `<size LE16>` |
| `0x0A09` | Reload NVKey | `<key LE16>` |
| `0x0900` / `0x0901` | Set / get module state | `<module LE16> [value]` (module 0 = PEQ preset, 6 = game mode) |
| `0x0D00` | Get relay destinations (type 5 = partner earbud) | (none) |
| `0x0D01` | Relay a RACE packet to the partner earbud | `<dst type> <dst id> <inner packet>` |

Practical limits found on this firmware:

- RACE packets larger than **~512 bytes over BLE** are silently dropped. Over **SPP**, responses above **~667 bytes** are dropped, but writes of ~966 bytes are accepted. So large keys (e.g. the 960-byte `0xE106`) are written over SPP and read over BLE.
- **Run only one RACE client at a time.** NVKey read responses do not echo the key ID, so concurrent clients get each other's answers.
- Each earbud has its own NVDM. Every write has to go to the agent **and** to the partner via relay (`0x0D01`).

## Relevant NVKeys

IDs match Airoha's `nvkey_id_list.h` (public MTK IoT SDK mirrors). Struct layouts were inferred from a public Airoha Config Tool description dump and by reading the data.

| Key | Name | Notes |
|---|---|---|
| `0xE010` | Digital gain table, A2DP | `TotalIndex=17`, then `DigitalOutGainIndex[]` per volume level: `0,1,3,5,9,14,21,31,39,47,55,63,71,77,83,87,91` |
| `0xE020` | Analog gain table, A2DP | Same value (8) for every level, so analog gain is fixed |
| `0xE106` | `DSP_ALG_PARA_A2DP_AU_CPD` (960 B) | `ENABLE u8`, `REVISION u8`, `CPD_AU_MODE u16` (0/2 = single band), ..., `AUH_CPD_THRD / level_two / level_three / out_max` as Q27 u32 at offset 34: `0x0721482C` = **-1.00 dBFS**, `0x08000000` = 0 dBFS |
| `0xE107` | Line-in CPD | Unused on TWS earbuds |
| `0xF233` | PEQ audio path table | A2DP -> `0xF234` |
| `0xF234` | PEQ group table | 4 presets -> coefficient keys `0xF260..0xF263`. There is **no "EQ off" value**: preset 0 is silently ignored |
| `0xF260..0xF263` | PEQ coefficient sets | See format below |

### PEQ coefficient format

```
02 00 00 00                       header (2 sample-rate blocks)
<rate_id u16> <n_shorts u16> ...  rate_id 1 = 44.1 kHz, 2 = 48 kHz
  shorts[0]        = number of biquads (up to 10)
  per biquad:      b0, b1, b2, a1, a2  as int32 split into (hi u16, lo u16), value >> 8
                   b0, b2, a2 in Q23; b1, a1 in Q22
                   numerator of each stage is pre-divided by a per-stage factor k_i
  last 2 shorts    = output gain, Q18, which also multiplies back the product of k_i
```

Filter types offered by the vendor library: peaking, low shelf, high shelf, low-pass, high-pass. All are IIR biquads. There is no FIR stage in the A2DP path.

## The signal chain, and how it was established

```
decode -> [1] PEQ + output gain -> [2] E106 limiter + digital volume -> DAC -> [3] fixed analog gain -> driver
```

| Claim | Evidence | Confidence |
|---|---|---|
| Digital volume lives inside (or depends on) the E106 module | With `ENABLE=0`, phone volume control stopped working and edits to `0xE010` had no audible effect. Restoring `ENABLE=1` brought volume control back | High (measured) |
| Analog gain is fixed | `0xE020` is constant across all levels | High (read) |
| PEQ is upstream of the limiter | A copy of the factory preset with -12 dB output gain removed the pumping at both low and high volume | High (measured) |
| Internal path has headroom above 0 dBFS | Limiter levels are Q27 in 32-bit words (0 dBFS = 2^27, room up to ~+24 dB). The vendor EQ library caps a curve's peak at 8x (+18 dB). Over-full-scale EQ output produced pumping, not hard clipping | Medium (inferred) |
| Fixed-point, not float | Coefficients are Q-format, and each stage is pre-scaled to avoid overflow | Medium (inferred) |

### Why the factory preset pumps

Decomposing factory preset 2 (`0xF261`) into its 10 biquads:

| # | Type | Freq | Gain |
|---|---|---|---|
| 2 | peak | 40 Hz | +8 dB (Q 0.7) |
| 3 | low shelf | 30 Hz | +5 dB |
| 8 | peak | 130 Hz | -5 dB |
| ... | | | |
| - | overall gain | all | **+4 dB** |

That gives about +12.8 dB at 31 Hz and +4 dB everywhere else. With music mastered close to 0 dBFS, the limiter at -1 dBFS engages on nearly every beat.

## The fix

1. **Keep `0xE106` at factory values** (limiter enabled).
2. Write a preset whose curve stays mostly below -1 dBFS where music has energy. The final curve here is factory preset 2 with these changes:
   - 16.7 kHz peak: +10 -> +6 dB (Q ~4)
   - 40 Hz peak +8 dB -> **50 Hz low shelf +10 dB** (S = 1)
   - overall level **-18 dB** relative to factory (stored output gain -12.25 dB)
3. Write it to preset 1 (the default slot) and preset 3, on both earbuds, then select the preset.

Result: no audible pumping at any volume, phone volume control works, and about 80% phone volume is plenty loud.

The resulting coefficient blob is in `backup/F26x_v6_ls50+10_16k7+6_minus6.hex`.

## What did not work (and why)

| Attempt | Result |
|---|---|
| `E106 ENABLE=0` | Pumping gone, but volume control gone too (the volume lives in that module) |
| Realtime PEQ `0x0E03` | Returns success but had no audible effect on this firmware, and gets reset by ANC mode changes |
| PEQ preset 0 ("off") | Silently ignored. Not a valid preset |
| Editing `0xE010` to raise volume | No effect while E106 was disabled. Not needed in the end |

## Tools

Python 3 on macOS (`pip install bleak pyobjc-framework-IOBluetooth numpy`). The earbuds must be connected to the Mac (BLE tools), or paired and in range (SPP tools: `export RACE_BDADDR=AA-BB-CC-DD-EE-FF`).

| Tool | Purpose |
|---|---|
| `tools/race.py` | BLE RACE client: `info`, `raw`, `nvread`, `partner`, `backup`, `nvscan` |
| `tools/race_rfcomm.py` | SPP/RFCOMM RACE transport |
| `tools/peq_design.py` | Design RBJ biquads, pack them into Airoha format, verify by decoding |
| `tools/peq_bands.py` / `tools/peqdecode.py` | Decompose / plot stored presets |
| `tools/preset_edit.py` | Replace individual bands in a stored preset, keeping the rest and the overall level |
| `tools/preset_gain.py` | Change only a preset's output gain |
| `tools/write_preset_rf.py` | Write a preset to both earbuds over SPP, verify, reload, select |
| `tools/write_rf.py`, `tools/rf_verify_reload.py` | Write / verify large keys (e.g. `0xE106`) over SPP |
| `tools/gainlevel.py`, `tools/peqset.py`, `tools/gamemode.py`, ... | Smaller helpers used during the investigation |

`backup/` holds the factory values of the keys that were touched (DSP, gain tables, EQ presets) and every intermediate curve. **Always dump your own unit's keys before writing anything.** Firmware and tuning differ between batches.

## Disclaimer

- **No affiliation.** This project is not affiliated with, endorsed by, or supported by Airoha Technology Corp., MediaTek Inc., Apple Inc., the manufacturer or seller of any earbuds, or the developers of any companion apps (e.g. FlyCC, CloudCC, Airoha SDK/UT tools). All product names, trademarks and registered trademarks are the property of their respective owners and are used only for identification.
- **No vendor code.** No proprietary firmware, SDK source or app binaries are included. Protocol and data-format notes come from interoperability analysis of a device the author owns, and from public sources.
- **Use at your own risk.** Writing NVKeys changes persistent device configuration. It may break features (e.g. the companion app may stop recognising the device), void your warranty, or leave the device in an unusable state. The software is provided "as is", without warranty of any kind (see `LICENSE`). Only modify devices you own.
- **Firmware differs.** NVKey IDs, layouts and values here were observed on one AB1562E unit. Your device may differ. Verify everything against your own dump.

### Hearing safety warning

**Changing DSP gain, EQ or limiter settings can produce sudden, extremely loud sound that can cause permanent hearing damage.**

- Take the earbuds **out of your ears** (or set the volume to minimum) before writing any setting, and raise the volume slowly afterwards.
- **Never disable the output limiter** to "get more volume". It is also the last protection against full-scale bursts.
- Large positive EQ gains, especially at low frequencies, can drive the signal far above full scale: expect distortion and painful levels.
- Stop immediately if you hear distortion, ringing, or feel discomfort.

## License

[MIT](LICENSE). Short, permissive and compatible with almost anything, which suits a small set of research scripts and notes. Attribution is appreciated.

## References

- ERNW, *race-toolkit* and white paper on Airoha RACE: <https://github.com/auracast-research/race-toolkit>
- JBL Tune 770NC RACE / PEQ notes (AB1562/AB1568): <https://github.com/Wayn-Git/JBL-Headphones-Linux>
- Skullcandy Crusher ANC 2 RACE notes: <https://github.com/MosheWelcher/skullcandy-bragi-re>
- Airoha NVKey ID list (MTK IoT SDK mirror): `middleware/MTK/nvdm/inc/nvkey_id_list.h`
- RBJ Audio EQ Cookbook (biquad formulas)

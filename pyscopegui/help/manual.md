# pyscopegui manual

## Basics

- [Your files](files.md) --- what pyscopegui keeps, and where, workspaces: one for each bench, and uninstalling
- [Saving and opening captures](captures.md) --- a capture kept to look at again, and CSV files opened
- [Panes and layout](panes.md) --- docking, floating, pinning, more than one plot

## Panes

- [Channels and Plot](plot.md) --- analog and logic channels on one time axis
- [Instrument](instruments.md) --- choosing an instrument, running it, and setting it up
- [Event Log](event-log.md) --- everything the tool says, and at what level
- [Instrument traffic](traffic.md) --- every command and answer, while it is open
- [Python Console](console.md) --- Python, with commands to drive the scopes
- [Decoding buses](decoding.md) --- CAN, UART, SPI, I²C and parallel buses read off channels, and the Decoded buses pane

## Instruments

- [PicoScope 2000 series](picoscope.md) --- the 2202 to 2205A, the 2206 to 2408B and the MSOs, their logic inputs and signal generator
- [pycangui signals](pycangui.md) --- the signals pycangui decodes from a CAN bus, as channels
- [Rigol DS1000Z](rigol.md) --- Rigol's DS1000Z and MSO1000Z scopes, over the network or USB
- [Tektronix TDS and TPS 2000](tektronix.md) --- Tektronix's TDS200, TDS1000, TDS2000 and TPS2000 scopes, over a serial port or USB
- [Scopes on USB](usb.md) --- a Rigol or Tektronix on USB, with the maker's software or without it, on each system

## Also

- [UDP multicast](udp-multicast.md) --- how far the CAN sent on and pycangui's signals go: off, this computer, or the local network

- [About, licences and updates](about.md)
- [Changes](changelog.md) --- what each version added, changed and fixed

[&larr; Contents](manual.md)

# Scopes on USB

A Rigol or Tektronix scope on USB is reached through a *VISA library*, the usual way programs
talk to bench instruments. Two are looked in, in turn:

1. **One installed on the computer**, if there is one: the scope maker's own -- Rigol's
   UltraSigma, Tektronix's TekVISA -- or National Instruments' NI-VISA or Keysight's IO
   Libraries. Nothing more is needed with one of these.
2. **pyvisa-py**, which comes with pyscopegui and reaches the scope through libusb. It is
   used where the computer has no VISA library, or has one that does not list the scope.

The [Event Log](event-log.md) says what each lists, when no scope is found.

## Without the maker's software

What pyvisa-py needs differs from one system to the next.

### macOS

Nothing: plug the scope in and open it.

### Linux

Linux lets only the administrator open a USB device until a *udev rule* says otherwise. Put
these two lines in a file named `/etc/udev/rules.d/70-pyscopegui.rules`:

```
SUBSYSTEM=="usb", ATTRS{idVendor}=="1ab1", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="0699", TAG+="uaccess"
```

The first is Rigol's scopes, the second Tektronix's. Then run
`sudo udevadm control --reload-rules`, and unplug the scope and plug it in again.

### Windows

Windows reaches a USB device only through the driver given to it, and has none of its own
for a scope. The maker's software installs one; without it, give the scope the **WinUSB**
driver, once, with [Zadig](https://zadig.akeo.ie):

1. Plug the scope in, and start Zadig.
2. **Options > List All Devices**, and choose the scope in the list.
3. Choose **WinUSB** as the driver to put in its place, and press **Replace Driver** (or
   **Install Driver**, where it had none).

The scope keeps that driver on this computer. While it has it, the maker's software and other
VISA libraries do not see the scope: to give it back, uninstall the device in Device Manager,
ticking *Delete the driver software for this device*, and plug the scope in again.

On **Windows on ARM64**, libusb does not come with pyscopegui, as none is published ready-made
for it: put `libusb-1.0.dll`, for ARM64, in a folder on the PATH.

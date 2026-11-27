# Setting up the printer

Bambu Panda Home talks to the printer over your local network, using the same protocol Bambu Studio uses in LAN mode:
MQTT over TLS (port 8883) for status and commands, and FTPS (port 990) to put the file on the SD card. The camera uses
RTSPS (port 322).

## What you need

| Value | Where to find it |
|---|---|
| **IP address** | On the printer: Settings → Network. Give the printer a fixed IP (a DHCP reservation in your router), so it does not change. |
| **Serial number** | On the label on the printer, or in Bambu Studio (Device tab). |
| **LAN access code** | On the printer: Settings → Network (or the LAN mode screen). Put it in `PRINTER_ACCESS_CODE`. |

## Two settings that must be on

1. **LAN-only mode** on the printer.
2. **Developer mode**, which you can only switch on after LAN-only mode. Without it the printer refuses commands from
   other programs, and you will see "MQTT connection refused" or a status that works while printing does not.

Do this when the printer is idle, not during a print. For the camera also enable **LAN mode liveview**.

## Network

- The computer that runs the app must be able to reach the printer on ports 8883, 990 and 322. If your printer sits in
  a separate network or VLAN (IoT), make sure the router allows these ports from the app to the printer.
- The printer never needs to be reachable from the internet. Do not expose it.
- The printer needs an **SD card**: it only prints files it has on the card.

## If the printer cannot find the uploaded file

The app uploads the file with FTPS and then tells the printer where it is with a URL. That URL is built from
`PRINT_URL_TEMPLATE`. The example config uses `ftp://{name}`. If your printer answers with an error or does nothing
after "Start print", try `file:///sdcard/{name}` instead (or the other way around).

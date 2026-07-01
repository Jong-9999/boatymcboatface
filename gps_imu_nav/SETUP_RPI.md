# Running the receiver on a Raspberry Pi (systemd)

The Arduino connects to the Pi over USB and appears as a serial device.
This guide runs `receiver.py` as a **systemd service** so it starts on boot,
restarts automatically if it crashes or the Arduino is replugged, and logs to
a CSV file.

There are two routes:

- **Quick:** run `install.sh` — it does everything below for you.
- **Manual:** follow the numbered steps if you want to understand or customize
  each part.

---

## 0. Get the files onto the Pi

Copy the whole `gps_imu_nav/` folder to the Pi, e.g. into your home directory.
From your PC:

```bash
scp -r gps_imu_nav pi@raspberrypi.local:~/
```

Then SSH in and `cd ~/gps_imu_nav`.

Find out what the Arduino is called:

```bash
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```

- `/dev/ttyACM0` — genuine Uno / R4 / boards with an ATmega16U2 USB bridge.
- `/dev/ttyUSB0` — clones with a CH340 or FTDI USB-serial chip.

Remember which one; you'll need it below.

---

## Quick route — one script

```bash
cd ~/gps_imu_nav
chmod +x install.sh
./install.sh                 # auto-detects the port
# or force it:  ./install.sh /dev/ttyUSB0
```

The script creates a virtualenv, installs `pyserial`, grants serial
permission, writes the systemd unit with the correct paths, and starts it.
**Reboot once** afterward if this was the first time your user was added to the
`dialout` group:

```bash
sudo reboot
```

Skip to [Verifying it works](#verifying-it-works).

---

## Manual route — step by step

### 1. Python environment

```bash
cd ~/gps_imu_nav
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

A virtualenv keeps `pyserial` isolated from the system Python.

### 2. Serial port permission

The service runs as your user, which must be in the `dialout` group to open
serial devices:

```bash
sudo usermod -aG dialout $USER
```

This only takes effect after a logout/login or reboot — do it now or at the end.

### 3. Log directory

```bash
mkdir -p ~/gps_imu_nav/logs
```

The service appends parsed rows to `logs/flight.csv`.

### 4. Install the systemd unit

A ready-made template is in `gps-imu.service`. It assumes the user `pi`, the
path `/home/pi/gps_imu_nav`, and port `/dev/ttyACM0`. **Edit it if any of those
differ** (open it and adjust `User=`, `WorkingDirectory=`, and the `--port` in
`ExecStart=`), then install:

```bash
sudo cp gps-imu.service /etc/systemd/system/
sudo systemctl daemon-reload
```

### 5. Enable and start

```bash
sudo systemctl enable --now gps-imu.service
```

`enable` = start automatically on every boot. `--now` = also start it right now.

### 6. Apply group membership

If step 2 was the first time you joined `dialout`, reboot so it takes effect:

```bash
sudo reboot
```

---

## Verifying it works

```bash
# Is it active/running?
systemctl status gps-imu.service

# Live stream of the parsed output (Ctrl-C to stop watching; service keeps running)
journalctl -u gps-imu.service -f
```

You should see lines like:

```
mag[uT] (+23.44,-5.12,-40.06)  hdg 187.3  roll  -1.2  pitch  +4.5  GPS no-fix  sats 0  hdop 99.99
```

The CSV log grows at `~/gps_imu_nav/logs/flight.csv`.

---

## Day-to-day commands

| Task | Command |
|------|---------|
| Status | `systemctl status gps-imu.service` |
| Live logs | `journalctl -u gps-imu.service -f` |
| Restart (after editing `receiver.py`) | `sudo systemctl restart gps-imu.service` |
| Stop | `sudo systemctl stop gps-imu.service` |
| Disable auto-start on boot | `sudo systemctl disable gps-imu.service` |
| View last 100 log lines | `journalctl -u gps-imu.service -n 100` |

---

## Troubleshooting

**`status` shows `Permission denied` on the port**
Your user isn't in `dialout` yet, or you haven't rebooted since adding it.
Run `groups` — you should see `dialout`. If not: `sudo usermod -aG dialout $USER && sudo reboot`.

**`No serial port found` / `could not open port`**
The device name is wrong or the Arduino isn't plugged in.
Check `ls /dev/ttyACM* /dev/ttyUSB*`, then edit the `--port` in
`/etc/systemd/system/gps-imu.service` and
`sudo systemctl daemon-reload && sudo systemctl restart gps-imu.service`.

**Port name keeps changing (`ACM0` ↔ `ACM1`) after replugging**
`receiver.py` already retries and re-detects on disconnect, so this usually
self-heals. For a permanently stable name, add a udev symlink:

```bash
# Find the adapter's vendor id
udevadm info -a -n /dev/ttyACM0 | grep idVendor | head -n1
```

Create `/etc/udev/rules.d/99-arduino.rules` (2341 is Arduino's vendor id;
use whatever the command above reported):

```
SUBSYSTEM=="tty", ATTRS{idVendor}=="2341", SYMLINK+="arduino"
```

Reload and point the service at the stable name:

```bash
sudo udevadm control --reload && sudo udevadm trigger
# then set --port /dev/arduino in the unit file and restart the service
```

**Nothing in the logs at all**
Confirm the Arduino is actually sending: `sudo cat /dev/ttyACM0` should show
CSV lines. If it's garbled, the baud is wrong (sketch uses 115200). If it's
empty, check the USB cable (some are power-only) and that the sketch is flashed.

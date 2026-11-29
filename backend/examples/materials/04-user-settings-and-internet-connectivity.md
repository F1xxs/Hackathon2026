# Lecture 4: User Settings and Internet Connectivity

## Purpose

An IoT device needs configuration that can change after deployment. Wi-Fi credentials, units, measurement intervals, broker addresses, and service credentials must not be hard-coded in firmware. This lecture introduces persistent user settings, network control, time synchronization, and runtime package installation for a MicroPython device based on the Raspberry Pi Pico 2 W.

## Runtime settings

Use a data model to validate values while the device is running. A common structure is a top-level `Settings` object containing nested models such as `WiFi`, `MQTT`, `AP`, and `Admin`. Each model should provide defaults and validators.

```python
class WiFi(BaseModel):
    ssid: str | None = None
    password: str | None = None
    timeout: int = 10


class Settings(BaseModel):
    wifi: WiFi = Field(default_factory=WiFi)
    units: str = "metric"
```

The values are stored in `settings.json` under the device data directory. The same file is loaded after every boot. Validation should reject invalid units, non-positive timeouts, malformed broker addresses, and invalid MQTT topic prefixes. Invalid stored data should return the device to a safe setup or factory-reset state rather than letting it fail unpredictably later.

Factory reset is a device state. It creates the data directory when necessary, writes default settings, and restarts the device. The startup state machine should distinguish between missing settings, malformed settings, valid settings, a short setup-button press, and a long reset press. A service pin or diagnostic mode can provide a recovery path when normal startup cannot complete.

## Service terminal

The service terminal exposes settings through commands:

- `settings show` prints the complete configuration.
- `settings get <path>` prints one value.
- `settings set <path> <value>` changes a value in memory.
- `settings load` reloads values from the settings file.
- `settings save` persists the current values.
- `reset factory` can restore defaults.

Commands should print clear errors and leave the previous value unchanged when validation fails. Saving settings must be explicit so a failed experiment does not destroy a working configuration.

## Wi-Fi abstraction

The Raspberry Pi Pico 2 W contains a CYW43439 Wi-Fi module. MicroPython controls it through `network.WLAN`. Wrap this library in a device class so the rest of the application does not depend directly on hardware initialization details.

The station interface uses `network.STA_IF`. It can scan nearby networks, connect with an SSID and password, report its status, return the current IP address and hostname, disconnect, and deactivate the radio. The connection timeout comes from `Settings.wifi.timeout`.

After a successful connection, the device can set a stable network hostname with `network.hostname()`. The hostname should follow a predictable device naming scheme so it is easy to find on the local network.

Connection failures must be handled explicitly:

- Invalid credentials or an authentication failure produces a readable error.
- A network that is out of range produces a timeout.
- Missing Wi-Fi configuration after factory reset produces a message such as `WiFi is not configured.`
- Every failure path disconnects and deactivates Wi-Fi before the device enters sleep.

## Network states

The device state machine uses separate states for connecting and disconnecting. `ConnectNetwork` reads the configured SSID and password and opens the station connection. `DisconnectNetwork` closes the connection and disables the radio.

The device normally sleeps between measurements. Keeping Wi-Fi active while sleeping wastes power and may expose the device unnecessarily. Serve the network job, then disconnect and deactivate the radio. A cleanup operation should also run when an exception interrupts the network state.

## Time synchronization

The internal real-time clock is lost or inaccurate after power loss. A DS3231 or another external RTC can preserve time, while NTP supplies a trusted network time.

The synchronization sequence is:

1. Connect to Wi-Fi.
2. Read time from the configured NTP server.
3. Update the external RTC and the internal `machine.RTC`.
4. Continue with the measurement and publishing workflow.

The RTC service command should support `now`, `set`, `sync`, and `restore`. `restore` initializes the internal clock from the external RTC after boot. If NTP is unavailable, log the cause and continue with the best locally available time unless the application requires strict time accuracy.

## Installing packages at runtime

MicroPython has a small built-in library set. Additional libraries can be installed with `mip`, which downloads packages from the internet. A device must have network connectivity before installation starts.

The package command should:

- Verify that Wi-Fi is connected.
- Accept exactly one package name for an install operation.
- Report the package being installed and whether installation completed.
- Store installed files under `/lib`, where MicroPython imports them.
- Produce a clear error when no network is available.

Examples include `umqtt.simple`, `microdot`, `utemplate`, and standard helper packages. Avoid clearing `/lib` and the data directory during routine firmware updates because those directories contain installed dependencies and user configuration.

## Key ideas

Persistent settings separate deployment configuration from firmware code. Hardware wrappers keep MicroPython device APIs behind project interfaces. State transitions make failures and cleanup explicit. Wi-Fi is opened only for the work that needs it, NTP repairs time after connectivity, and runtime packages extend the device without rebuilding the complete firmware.

# Lecture 6: Embedded Web Interface

## Purpose

A new IoT device may have no Wi-Fi configuration and therefore cannot be reached on a normal network. The device creates its own Wi-Fi access point and serves a small web application. A phone or computer connects to that access point, completes the initial setup, and configures the device for normal operation.

The embedded interface also supports administrative settings, commissioning checks, and a restart action. It uses Microdot for routing, HTML templates for presentation, and password protection for privileged routes.

## Access-point mode

The CYW43439 has two network interfaces. `network.STA_IF` connects to an existing Wi-Fi network. `network.AP_IF` creates a local access point. Both interfaces can be active at the same time.

Wrap the access point in a separate device class. Its defaults should include a stable SSID derived from the device identity and an optional password. The station and access-point classes can share a common Wi-Fi base class for repeated operations.

The default address is usually `192.168.4.1`. After the device creates the network, a client should connect to the SSID and open `http://192.168.4.1/` in a browser. The web interface must remain small enough for an embedded device and should not expose files outside its public static and template directories.

## Startup states

The state machine selects the startup path:

- `Configuration` when settings are missing, malformed, or a setup button was pressed.
- `FactoryReset` when a long button press requests deletion of settings.
- `Measurement` when valid settings are available and no setup mode was requested.

`Configuration` enables the access point, starts the web server, and shows a setup page. It should keep the device in setup mode until the user completes or abandons configuration. An inactivity timeout can save power and return the device to a safe state.

## Microdot web server

Microdot is a small asynchronous web framework for MicroPython. A route is an HTTP method and path handled by an asynchronous function.

```python
from microdot import Microdot

app = Microdot()


@app.get("/")
async def index(request):
    return "Internet of Things device"
```

Start the server with `app.run()` from the configuration state. The first page can be plain text, but the complete interface should render HTML with the correct response type.

Static files such as CSS and JavaScript are served under `/static/<path>`. The handler should restrict paths to the public static directory, reject traversal, and never serve `settings.json`. Missing files return HTTP 404.

## Templates

Microdot can work with `utemplate` to separate HTML from MicroPython code. Initialize the template directory before handling requests and set HTML as the response content type.

The templates can share a header and footer through an include instruction. A shared layout keeps navigation and styling consistent without template inheritance.

Typical pages are:

- `index.html` for device identity, network name, version, and status.
- `setup.html` for the initial administrator account.
- `settings.html` for Wi-Fi, MQTT, units, and other configurable values.
- `commissioning.html` for the setup verification result.

Shared state such as device name, build version, and current configuration is passed into the template render call. HTML must escape user-provided values to avoid injecting markup.

## Administrator setup

On first access, the device has no administrator account. Redirect `/` to `/setup` until an account exists. `/setup` supports both `GET` and `POST`:

- `GET` displays the account form.
- `POST` reads `username` and `password` from `request.form`.

Create an `Admin` model and validate the fields. The password requirement should be enforced on the server as well as in the browser. On invalid input, render the form again with an error. On success, save the administrator in settings and redirect to the main page. Opening `/setup` after an account exists redirects to `/`.

Form fields arrive as strings. Convert numeric and boolean values to their model types before saving them. If validation fails, preserve the entered values where safe and show a useful message.

## Settings form

The settings page can update Wi-Fi credentials, MQTT broker data, temperature units, measurement intervals, and access-point credentials. Treat the submitted form as one complete configuration update. Validate the constructed settings object before replacing the persisted settings.

Do not transmit or render stored passwords unnecessarily. Use password fields and avoid logging request bodies. The route that saves settings is privileged, so protection applies to both `GET` and `POST`; protecting only the display route leaves the update endpoint open.

## Commissioning

Before normal operation, the user can ask the device to verify the new configuration. The commissioning state:

1. Connects to the configured Wi-Fi network.
2. Synchronizes time through NTP.
3. Connects to the MQTT broker.
4. Publishes an online status.
5. Disconnects from the broker and Wi-Fi.

The result page explains which stage failed. Common failures are an incorrect Wi-Fi password and invalid MQTT credentials. On failure, the device returns to configuration mode so the user can repair settings through the access point.

After successful commissioning, stop the web server and disable the access point. The client connection will close, which is expected. The device can then reboot into normal measurement mode or continue through the normal measurement state.

## Route protection

Microdot provides `BasicAuth` for HTTP basic authentication. The verification function compares the submitted username and password with the configured administrator account. Use constant-time comparison where the platform provides it.

Protect administrative routes such as `/settings` and `/restart`. The public landing page can remain available for basic status, but it must not disclose credentials or private configuration. Incorrect authorization returns HTTP 401 and the browser asks for credentials again.

The restart route accepts a protected `POST` request and restarts the device. A restart button should submit a form, not a safe `GET` link. The response can explain that the device is restarting before the network connection disappears.

## Security and recovery

The initial access point is a privileged setup channel. When possible, require an access-point password and protect administrative pages with the administrator account. Never serve the settings file as a static asset. Limit setup mode by timeout and make factory recovery available through a physical button or service path.

## Key ideas

The access point solves first-run connectivity. A state machine chooses setup, reset, or normal operation. Microdot provides a compact web application, templates separate HTML from device logic, and validated forms update typed settings. Commissioning proves that saved credentials work before the device leaves setup mode. Password protection must cover every administrative route and every sensitive HTTP method.

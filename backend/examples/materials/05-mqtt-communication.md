# Lecture 5: MQTT Communication

## Purpose

MQTT is a lightweight publish-subscribe protocol for devices with limited resources. In a smart-building architecture it connects sensors and controllers to services across several network layers. Messages are JSON objects so the same data contract can be consumed by embedded devices, gateways, dashboards, and backend services.

The device uses MQTT for telemetry, current status, remote settings, and commands. A device normally wakes, connects to Wi-Fi, connects to the broker, exchanges messages, disconnects, and sleeps.

## Client library

MicroPython does not include an MQTT client in the default RP2 firmware. Install `umqtt.simple`. It provides a small blocking client with QoS 0 and QoS 1 publishing. It does not support QoS 2 and does not reconnect automatically. Long-running connections must keep the broker connection alive. `umqtt.robust` can be used when automatic reconnection is needed.

The client should be wrapped by a project service. The wrapper owns connection state and translates library exceptions into project exceptions such as `MQTTError` and `NetworkError`.

## Configuration and topics

MQTT settings include broker host, port, username, password, TLS option, and topic prefix. The conventional plain port is `1883`; encrypted MQTT commonly uses `8883`.

The device base topic is:

```text
<topic_prefix>/<device_id>
```

For example:

```text
kpi/caprica/thsensor/ab123cd
```

Validate the broker as a hostname or IP address. Reject topic prefixes that contain MQTT wildcards, malformed separators, or unexpected empty levels. Build the base topic in one method so every publish and subscribe operation uses the same naming rule.

The main topics are:

- `<base_topic>/data` for measurement telemetry.
- `<base_topic>/status` for online, sleeping, and offline state.
- `<base_topic>/set` for remote setting changes.
- `<base_topic>/set/result` for the result of a setting change.
- `<base_topic>/cmd` for device commands.

## Connection lifecycle

`ConnectNetwork` connects to Wi-Fi and then to the MQTT broker. It should not attempt an MQTT connection when Wi-Fi failed. `DisconnectNetwork` disconnects from the broker before disabling Wi-Fi so the broker receives a clean close.

The MQTT command provides `connect`, `disconnect`, `pub`, `sub`, `unsub`, and `clear` operations. `connect` creates the client with the configured broker, credentials, and keepalive value. Calling connect when a client already exists is an error. Calling disconnect without a connection is also an error.

Publishing converts the Python message model to compact JSON. A publication failure must preserve enough information to identify the broker error. Connection failure paths should distinguish network unreachability from broker authentication or authorization failure.

## Telemetry

Measurements are published to `<base_topic>/data`. The message contract includes the device identity, timestamps or metric objects, and a compatible schema version when required by the wider system. The embedded model should match the shared JSON contract used by backend consumers.

The device should publish only when the broker connection succeeded. When either Wi-Fi or MQTT is unavailable, the state machine records the error and proceeds through cleanup and sleep. It should not leave the radio active while waiting indefinitely.

## Status and retained messages

Publish status to `<base_topic>/status` with the MQTT `retain` flag. The broker stores the most recent retained message and delivers it immediately to a new subscriber. This is useful while the battery-powered device sleeps between short connections.

Typical states are:

- `online` when the device has reached the broker.
- `sleeping` when the current exchange is complete and the device is about to sleep.
- `offline` when a connection ends unexpectedly.

Publish the current status soon after connecting and publish a final sleeping status before a clean disconnect. A new MQTT client that subscribes while the device is asleep should immediately receive the retained state.

Use MQTT last will and testament for unexpected disconnects. At connect time the client registers an offline message for the status topic. If the connection disappears without a clean disconnect, the broker publishes the will. This prevents stale retained `online` state from remaining after a power failure or network loss.

## Remote settings

The OTA state receives retained messages from `<base_topic>/set` and `<base_topic>/cmd`. Subscribe during state entry and unsubscribe during state exit. The `umqtt.simple` callback only receives messages; the application still calls the client's message-check method to process queued messages.

Remote settings messages can contain several changes in one JSON object. Apply them as one validated update so a partially valid request does not leave inconsistent state. Security-sensitive values such as Wi-Fi SSID or password should not be remotely changed unless a recovery path exists, because a bad value can disconnect the device permanently.

After processing a setting update, publish a retained result to `<base_topic>/set/result`. The result should distinguish:

- Accepted values.
- Forbidden setting paths.
- Invalid values.
- Mixed requests containing both allowed and rejected changes.

Commands are handled separately on `<base_topic>/cmd`. Command results and retained state make remote operations observable from MQTT Explorer or another monitoring client.

## Retained message cleanup

A retained message remains on the broker until it is replaced or deleted. Process remote setting and command messages once, then clear each retained topic so the same request is not executed again at the next connection.

Clear a retained message by publishing an empty retained payload to the same topic. This is a broker command, not a normal application message. The MQTT command should expose a `clear <topic>` operation so the service terminal can remove stale retained requests explicitly.

## Key ideas

MQTT separates message producers from consumers through topics and a broker. JSON models provide typed contracts. Topic naming is deterministic. Retained status messages support sleeping devices, while retained requests must be cleared after processing. Last-will messages prevent stale online state, and the state machine keeps Wi-Fi, broker connections, and power usage under control.
